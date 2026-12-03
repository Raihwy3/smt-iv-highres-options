#!/usr/bin/env python3
"""Emulation verification for Apocalypse-inspired Gameplay options."""
import argparse, json, sys
from pathlib import Path
from arm_subset import Arm

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
from build_patch import apply_ips

GAMEPLAY_FLAGS = 0x4eff88
BATTLE_PARTNER = 0x4eff8c
FIELD_STATE = 0x49f91c

def ret(fn):
    def wrap(c):
        v = fn(c)
        if v is not None:
            c.r[0] = v & 0xffffffff
    return wrap

def make_cpu(code, stubs=None):
    c = Arm(code)
    if stubs:
        c.stubs.update({k: ret(v) for k, v in stubs.items()})
    return c

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dump', type=Path, required=True)
    ap.add_argument('--build', type=Path, required=True)
    args = ap.parse_args()
    syms = json.loads((args.build / 'manifest.json').read_text())['symbols']
    stock = (args.dump / 'exefs/code.bin').read_bytes()
    code = apply_ips(stock, (args.build / 'luma/titles/0004000000141C00/code.ips').read_bytes())

    # 1. Hama / Mudo SkillData live patch
    tbl_addr = 0x700000
    stubs = {
        syms['smt_table_handle']: lambda c: 0x700100 if (c.r[0] == 4 and c.r[1] == 0) else 0,
        syms['smt_table_data']: lambda c: tbl_addr,
        syms['smt_table_count']: lambda c: 100,
    }
    cpu = make_cpu(code, stubs)
    cpu.write(GAMEPLAY_FLAGS, 1)
    cpu.run(syms['smt_gameplay_apply'])
    assert cpu.read(tbl_addr + 48 * 104 + 35, 1) == 1
    assert cpu.read(tbl_addr + 48 * 104 + 44, 2) == 100
    assert cpu.read(tbl_addr + 48 * 104 + 47, 1) == 0
    cpu.write(GAMEPLAY_FLAGS, 0)
    cpu.run(syms['smt_gameplay_apply'])
    assert cpu.read(tbl_addr + 48 * 104 + 35, 1) == 2
    assert cpu.read(tbl_addr + 48 * 104 + 44, 2) == 0
    assert cpu.read(tbl_addr + 48 * 104 + 47, 1) == 1
    assert cpu.read(tbl_addr + 48 * 104 + 48, 1) == 30

    # 2. Battle Partner override
    guest_buf = 0x710000
    chosen = []
    p_stubs = dict(stubs)
    p_stubs[syms['smt_guest_state']] = lambda c: guest_buf
    p_stubs[syms['smt_set_battle_partner_raw']] = lambda c: (chosen.append(c.r[0]), 0)[1]
    cpu = make_cpu(code, p_stubs)
    cpu.write(guest_buf + 0x60a, 3, 2) # Jonathan
    cpu.write(guest_buf + 0x60c, 5, 2) # Isabeau
    cpu.write(guest_buf + 0x60e, 0, 2)
    cpu.write(BATTLE_PARTNER, 3) # Isabeau
    cpu.run(syms['smt_battle_partner_hook'], [3])
    assert chosen[-1] == 5
    cpu.write(BATTLE_PARTNER, 2) # Walter (not in party)
    cpu.run(syms['smt_battle_partner_hook'], [3])
    assert chosen[-1] == 3
    cpu.write(BATTLE_PARTNER, 3) # Story guest > 5 must not be overridden
    cpu.run(syms['smt_battle_partner_hook'], [7])
    assert chosen[-1] == 7

    # 3. Free Charon Revive
    cpu = make_cpu(code, {syms['smt_charon_fee_raw']: lambda c: 12345})
    cpu.write(GAMEPLAY_FLAGS, 0)
    assert cpu.run(syms['smt_charon_fee_hook']) == 12345
    cpu.write(GAMEPLAY_FLAGS, 4)
    assert cpu.run(syms['smt_charon_fee_hook']) == 0

    # 4. Passive Estoma
    enemy, fm, ps = 0x720000, 0x721000, 0x722000
    cpu = make_cpu(code, {
        syms['smt_enemy_set_state_raw']: lambda c: 0,
        syms['smt_field_mgr']: lambda c: fm,
        syms['smt_player_state']: lambda c: ps,
    })
    cpu.write(enemy + 0x50, 0, 1)
    cpu.write(enemy + 0x174, 3)    # normal enemy type
    cpu.write(enemy + 0x170, 12)   # enemy lv 12
    cpu.write(ps + 0x76, 30, 1)    # player lv 30
    cpu.write(fm + 0xdc0, 1)       # Estoma active
    cpu.write(FIELD_STATE + 0x199, 0, 1)
    cpu.write(GAMEPLAY_FLAGS, 0)
    cpu.run(syms['smt_estoma_body_hook'], [enemy, 2])
    assert cpu.read(FIELD_STATE + 0x199, 1) == 0
    cpu.write(GAMEPLAY_FLAGS, 8)
    cpu.run(syms['smt_estoma_body_hook'], [enemy, 2])
    assert cpu.read(FIELD_STATE + 0x199, 1) == 1
    # Boss/event enemy must NOT be repelled
    cpu.write(FIELD_STATE + 0x199, 0, 1)
    cpu.write(enemy + 0x50, 1, 1)
    cpu.run(syms['smt_estoma_body_hook'], [enemy, 2])
    assert cpu.read(FIELD_STATE + 0x199, 1) == 0

    # 5. Apocalypse Smirk: pierce + defender dodge/weakness removal with CPSR preservation
    unit = 0x730000
    cpu = make_cpu(code, {syms['smt_has_pierce_raw']: lambda c: 0})
    cpu.write(unit + 0x1c6, 0x10, 2)
    cpu.write(GAMEPLAY_FLAGS, 0)
    assert cpu.run(syms['smt_has_pierce_hook'], [unit, 2]) == 0
    cpu.write(GAMEPLAY_FLAGS, 2)
    assert cpu.run(syms['smt_has_pierce_hook'], [unit, 2]) == 1
    cpu.write(unit + 0x1c6, 0x00, 2)
    assert cpu.run(syms['smt_has_pierce_hook'], [unit, 2]) == 0

    def_extra = 0x740000
    cpu = make_cpu(code)
    cpu.write(def_extra + 0xfa, 0x10, 2)
    cpu.write(GAMEPLAY_FLAGS, 0)
    cpu.r[8] = def_extra
    cpu.n, cpu.z, cpu.c, cpu.v = False, True, False, True
    assert cpu.run(syms['smt_smirk_def_hook']) == 0x10
    assert (cpu.n, cpu.z, cpu.c, cpu.v) == (False, True, False, True)
    cpu.write(GAMEPLAY_FLAGS, 2)
    cpu.r[8] = def_extra
    cpu.n, cpu.z, cpu.c, cpu.v = True, False, True, False
    assert cpu.run(syms['smt_smirk_def_hook']) == 0
    assert (cpu.n, cpu.z, cpu.c, cpu.v) == (True, False, True, False)

    # 6. Apocalypse Smirk: 15% hit-rate penalty removal (r5 + 0xc6) + CPSR preservation
    def_unit = 0x741000
    cpu.write(def_unit + 0xc6, 0x10, 2)
    cpu.write(GAMEPLAY_FLAGS, 0)
    cpu.r[5] = def_unit
    cpu.n, cpu.z, cpu.c, cpu.v = False, True, True, False
    assert cpu.run(syms['smt_smirk_hit_r0_hook']) == 0x10
    assert (cpu.n, cpu.z, cpu.c, cpu.v) == (False, True, True, False)
    cpu.write(GAMEPLAY_FLAGS, 2)
    cpu.r[5] = def_unit
    assert cpu.run(syms['smt_smirk_hit_r0_hook']) == 0
    assert (cpu.n, cpu.z, cpu.c, cpu.v) == (False, True, True, False)
    cpu.write(GAMEPLAY_FLAGS, 0)
    cpu.r[5] = def_unit
    cpu.run(syms['smt_smirk_hit_r1_hook'])
    assert cpu.r[1] == 0x10
    cpu.write(GAMEPLAY_FLAGS, 2)
    cpu.r[5] = def_unit
    cpu.run(syms['smt_smirk_hit_r1_hook'])
    assert cpu.r[1] == 0

    # 7. Weakness hit strips defender's Smirk
    stripped = []
    ctx_holder, ctx_ptr = 0x742000, 0x742100
    cpu = make_cpu(code, {
        syms['smt_set_smirk_raw']: lambda c: (stripped.append((c.r[0], c.r[1], c.r[2])), 0)[1],
        syms['smt_roll_smirk_raw']: lambda c: 1,
    })
    cpu.write(ctx_holder, ctx_ptr)
    cpu.write(GAMEPLAY_FLAGS, 2)
    cpu.r[4] = ctx_holder
    cpu.r[9] = 7 # defender_id
    assert cpu.run(syms['smt_weak_strip_smirk_hook'], [3, 1, 2]) == 1
    assert stripped == [(ctx_ptr, 7, 0)]
    stripped.clear()
    cpu.r[4] = ctx_holder
    cpu.r[9] = 7
    assert cpu.run(syms['smt_weak_strip_smirk_hook'], [3, 1, 1]) == 1 # crit != weakness
    assert stripped == []

    # 8. Hama/Mudo + Smirk instant-kill bonus
    skill_row, atk_extra = 0x743000, 0x744000
    cpu = make_cpu(code, {
        syms['smt_get_skill_row_raw']: lambda c: skill_row,
        syms['smt_battle_unit_extra']: lambda c: atk_extra,
    })
    cpu.write(GAMEPLAY_FLAGS, 1)
    cpu.write(atk_extra + 0xfa, 0x10, 2) # Smirking
    assert cpu.run(syms['smt_skill_exec'], [48, ctx_ptr, 3]) == skill_row
    assert cpu.read(skill_row + 35, 1) == 1
    assert cpu.read(skill_row + 44, 2) == 100
    assert cpu.read(skill_row + 47, 1) == 1
    assert cpu.read(skill_row + 48, 1) == 30
    cpu.write(atk_extra + 0xfa, 0x00, 2) # Not Smirking
    assert cpu.run(syms['smt_skill_exec'], [48, ctx_ptr, 3]) == skill_row
    assert cpu.read(skill_row + 35, 1) == 1
    assert cpu.read(skill_row + 47, 1) == 0
    assert cpu.read(skill_row + 48, 1) == 0

    print('PASS: Gameplay hooks (Hama/Mudo+Smirk IK, Battle Partner, Free Charon, Passive Estoma, Apocalypse Smirk+strip)')

if __name__ == '__main__':
    main()
