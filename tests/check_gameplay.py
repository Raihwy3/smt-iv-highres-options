#!/usr/bin/env python3
"""Emulation verification for Apocalypse-inspired Gameplay options."""
import argparse, json, struct, sys
from pathlib import Path
from arm_subset import Arm

f2u = lambda x: struct.unpack('<I', struct.pack('<f', x))[0]
u2f = lambda x: struct.unpack('<f', struct.pack('<I', x))[0]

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

    # 2. Battle Partner override + None
    guest_buf = 0x710000
    chosen, cleared = [], []
    p_stubs = dict(stubs)
    p_stubs[syms['smt_guest_state']] = lambda c: guest_buf
    p_stubs[syms['smt_set_battle_partner_raw']] = lambda c: (chosen.append(c.r[0]), 0)[1]
    p_stubs[syms['smt_clear_battle_partner_raw']] = lambda c: (cleared.append(1), 0)[1]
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
    cpu.write(BATTLE_PARTNER, 4) # None -> clears partner for normal battles
    cpu.run(syms['smt_battle_partner_hook'], [3])
    assert len(cleared) == 1
    cpu.write(BATTLE_PARTNER, 4) # Story guest > 5 must NOT be cleared
    cpu.run(syms['smt_battle_partner_hook'], [7])
    assert len(cleared) == 1 and chosen[-1] == 7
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

    # 9. Strength scales Physical skills (Gun stays Dexterity)
    phys_row = 0x745000
    cpu = make_cpu(code, {syms['smt_get_skill_row_raw']: lambda c: phys_row})
    cpu.write(GAMEPLAY_FLAGS, 16) # GAMEPLAY_STR_PHYS
    cpu.write(phys_row + 41, 0x00, 1) # elem 0 = Phys
    assert cpu.run(syms['smt_is_phys_skill'], [10]) == 1
    cpu.fp[3], cpu.fp[20], cpu.fp[22] = f2u(0.5), f2u(20.0), f2u(100.0) # s20=Dx=20, s22=St=100
    cpu.r[7] = 10
    cpu.run(syms['smt_phys_stat_hook'])
    assert abs(u2f(cpu.fp[20]) - 110.0) < 1e-4 and abs(u2f(cpu.fp[3]) - 0.5) < 1e-6 # St + 0.5*Dx
    cpu.write(phys_row + 41, 0x10, 1) # elem 1 = Gun
    cpu.fp[3], cpu.fp[20], cpu.fp[22] = f2u(0.5), f2u(20.0), f2u(100.0)
    cpu.r[7] = 20
    cpu.run(syms['smt_phys_stat_hook'])
    assert abs(u2f(cpu.fp[20]) - 70.0) < 1e-4 # Dx + 0.5*St
    cpu.write(GAMEPLAY_FLAGS, 0) # Off -> vanilla even for Phys
    cpu.write(phys_row + 41, 0x00, 1)
    cpu.fp[3], cpu.fp[20], cpu.fp[22] = f2u(0.5), f2u(20.0), f2u(100.0)
    cpu.r[7] = 10
    cpu.run(syms['smt_phys_stat_hook'])
    assert abs(u2f(cpu.fp[20]) - 70.0) < 1e-4

    # 10. Smirk Bonuses: +50% Heal + Dekaja (skill 104) strips enemy Smirk
    ex_base = 0x746000
    dekaja_stripped = []
    def mock_extra(c):
        return ex_base + c.r[1] * 0x100
    def mock_heal_mult(c):
        c.fp[0] = f2u(2.0)
    cpu = make_cpu(code, {
        syms['smt_heal_mult_raw']: mock_heal_mult,
        syms['smt_battle_ctx_raw']: lambda c: ctx_ptr,
        syms['smt_battle_unit_extra']: mock_extra,
        syms['smt_get_skill_row_raw']: lambda c: skill_row,
        syms['smt_set_smirk_raw']: lambda c: (dekaja_stripped.append((c.r[1], c.r[2])), 0)[1],
    })
    cpu.write(ex_base + 1 * 0x100 + 0xfa, 0x10, 2) # ally 1 smirking
    cpu.write(ex_base + 5 * 0x100 + 0xfa, 0x10, 2) # enemy 5 smirking
    cpu.write(ex_base + 7 * 0x100 + 0xfa, 0x10, 2) # enemy 7 smirking
    cpu.write(GAMEPLAY_FLAGS, 2) # GAMEPLAY_SMIRK (includes +50% heal + Dekaja strip)
    cpu.run(syms['smt_heal_smirk_hook'], [1, 0])
    assert abs(u2f(cpu.fp[0]) - 3.0) < 1e-4 # 2.0 * 1.5
    cpu.run(syms['smt_heal_smirk_hook'], [0, 0])
    assert abs(u2f(cpu.fp[0]) - 2.0) < 1e-4 # ally 0 not smirking
    cpu.run(syms['smt_skill_exec'], [104, ctx_ptr, 0]) # ally casts Dekaja
    assert dekaja_stripped == [(5, 0), (7, 0)] # strips enemies only, not ally 1

    # 11. Fairer Demon Negotiation (TalkBaseData.tbb patch)
    talk_buf = 0x748000
    cpu = make_cpu(code, {syms['smt_file_load_raw']: lambda c: talk_buf})
    cpu.write(talk_buf + 0x480, 50, 2)
    cpu.write(talk_buf + 0x482, 80, 2)
    cpu.write(talk_buf + 0x484, 100, 2)
    cpu.write(talk_buf + 0xa10, 30, 2)
    cpu.write(talk_buf + 0xa12, 30, 2)
    cpu.write(talk_buf + 0xa40, 10, 2)
    cpu.write(talk_buf + 0xa42, 20, 2)
    cpu.write(GAMEPLAY_FLAGS, 32) # GAMEPLAY_FAIR_TALK
    assert cpu.run(syms['smt_talk_load_hook'], [0x749000]) == talk_buf
    assert cpu.read(talk_buf + 0x480, 2) == 85
    assert cpu.read(talk_buf + 0x482, 2) == 95
    assert cpu.read(talk_buf + 0x484, 2) == 100
    assert cpu.read(talk_buf + 0xa10, 2) == 5 and cpu.read(talk_buf + 0xa12, 2) == 5
    assert cpu.read(talk_buf + 0xa40, 2) == 0 and cpu.read(talk_buf + 0xa42, 2) == 5

    # 12. Half Gauntlet App Costs (table_id=13, lossless toggle)
    app_tbl = 0x750000
    app_stubs = {
        syms['smt_table_handle']: lambda c: 0x750100 if (c.r[0] == 13 and c.r[1] == 0) else 0,
        syms['smt_table_data']: lambda c: app_tbl,
        syms['smt_table_count']: lambda c: 4,
    }
    cpu = make_cpu(code, app_stubs)
    for i, cost in enumerate([10, 15, 25, 40]):
        cpu.write(app_tbl + i * 64 + 38, cost, 2)
    cpu.write(GAMEPLAY_FLAGS, 64) # GAMEPLAY_APP_COSTS
    cpu.run(syms['smt_gameplay_apply'])
    assert [cpu.read(app_tbl + i * 64 + 38, 2) for i in range(4)] == [5, 8, 13, 20]
    cpu.write(GAMEPLAY_FLAGS, 0)
    cpu.run(syms['smt_gameplay_apply'])
    assert [cpu.read(app_tbl + i * 64 + 38, 2) for i in range(4)] == [10, 15, 25, 40]

    # 13. Smirk Ailment Boost (+50% infliction rate on Smirk, skips IK=1, preserves CPSR Z)
    ail_stubs = {
        syms['smt_battle_unit_extra']: lambda c: ex_base + c.r[1] * 0x100,
    }
    cpu = make_cpu(code, ail_stubs)
    cpu.write(ex_base + 1 * 0x100 + 0xfa, 0x10, 2) # attacker 1 smirking
    cpu.write(ex_base + 2 * 0x100 + 0xfa, 0x00, 2) # attacker 2 not smirking
    def run_ail(flags, att_id, ail_id, z_flag):
        sp = 0x10000000
        cpu.r[5] = 0
        cpu.write(sp + 0x108, ctx_ptr)
        cpu.write(sp + 0x178, att_id)
        cpu.write(sp + 72, ail_id)
        cpu.fp[0] = f2u(50.0)
        cpu.fp[17] = f2u(1.0)
        cpu.write(GAMEPLAY_FLAGS, flags)
        cpu.z = z_flag
        cpu.run(syms['smt_ailment_smirk_hook'])
        assert cpu.z == z_flag, 'CPSR Z flag corrupted by smt_ailment_smirk_hook'
        return u2f(cpu.fp[21])
    assert abs(run_ail(0, 1, 5, 1) - 50.0) < 1e-4 # off -> no boost
    assert abs(run_ail(2, 2, 5, 0) - 50.0) < 1e-4 # not smirking -> no boost
    assert abs(run_ail(2, 1, 5, 1) - 75.0) < 1e-4 # smirking + ailment -> 1.5x (Z=1 preserved)
    assert abs(run_ail(2, 1, 5, 0) - 75.0) < 1e-4 # smirking + ailment -> 1.5x (Z=0 preserved)
    assert abs(run_ail(2, 1, 1, 1) - 50.0) < 1e-4 # smirking + IK(1) -> no boost

    # 14. War / Apocalypse Difficulty Tier (0x23ec68 hook)
    cur_diff = [2] # Master
    diff_stubs = {syms['smt_get_difficulty_raw']: lambda c: cur_diff[0]}
    cpu = make_cpu(code, diff_stubs)
    cpu.write(GAMEPLAY_FLAGS, 0) # Original -> native Master (0x439ae8 + 72)
    p = cpu.run(syms['smt_diff_params_hook'])
    assert p == 0x439ae8 + 72
    cpu.write(GAMEPLAY_FLAGS, 1 << 8) # War
    p = cpu.run(syms['smt_diff_params_hook'])
    vals = [u2f(cpu.read(p + i * 4)) for i in range(9)]
    assert abs(vals[0] - 0.70) < 1e-4 and abs(vals[1] - 1.00) < 1e-4 and abs(vals[2] - 1.30) < 1e-4 and abs(vals[8] - 1.00) < 1e-4
    cpu.write(GAMEPLAY_FLAGS, 2 << 8) # Apocalypse
    p = cpu.run(syms['smt_diff_params_hook'])
    vals = [u2f(cpu.read(p + i * 4)) for i in range(9)]
    assert abs(vals[0] - 0.60) < 1e-4 and abs(vals[1] - 0.90) < 1e-4 and abs(vals[2] - 1.40) < 1e-4 and abs(vals[8] - 1.00) < 1e-4

    print('PASS: Gameplay hooks (Hama/Mudo+Smirk IK, Partner+None, Charon, Estoma, Smirk+Ailment, Str Phys, Fair Talk, Half App Costs, War/Apoc Difficulty)')

if __name__ == '__main__':
    main()
