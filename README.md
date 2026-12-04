# SMT IV: Unofficial Definitive Edition

Display, control, and SMT IV: Apocalypse gameplay options for **Shin Megami Tensei IV**, plus 10 save slots and an offline **Add-On Content** browser.

| Version | Title ID |
| --- | --- |
| Europe | `0004000000141C00` |
| USA base game | `00040000000E5C00` |
| USA, with the update installed | `00040000000E5C00` |

Open **Settings** from Burroughs or the title screen to access Graphics, Controls,
Audio and Gameplay. In-game, open **Party → Partner** to choose your active battle
partner. Changes take effect immediately, and your settings are saved automatically.

## Install

1. Download the patch ZIP for your region from [Releases](https://github.com/Raihwy3/smt-iv-unofficial-definitive-edition/releases).
2. Copy its `luma` folder to the root of your SD card, replacing the included files.
3. Turn on **Enable game patching** in Luma3DS, then restart the game.

For USA, use the base-game ZIP if the update is not installed, or the update ZIP
if it is installed. They use the same title ID but different patches.
For the USA update build, remove any old `exheader.bin` from the title folder;
this build uses `code.ips` and `options.dat`.

No game artwork or fonts are bundled; the patch uses
those already in your game. You don't need to extract any game files to install it.

## Options

### Graphics

| Display Mode | Rendering |
| --- | --- |
| Original | Original anti-aliasing and 3D |
| Native 2D | 400×240, 2D |
| High-res 2D | 800×240, 2D |
| Supersample 2D | 400×480 downsampled to 400×240 |
| Supersample 3D | 400×480 per eye, downsampled to 400×240 per eye |

Choose 30 or 60 FPS, and toggle Ghosting and Bloom. The 60 FPS mode uses
navewave's interpolation patch. Performance depends on the scene and display mode.

### Controls

C-stick and ZL/ZR options use the extra controls on New Nintendo 3DS models; L/R rebinding, Gyro Look, and mirrored shoulder camera work on all 3DS models.

- C-stick camera control, with optional vertical movement.
- Horizontal and vertical sensitivity sliders.
- **Invert Camera** & separate **Invert Gyro**: Off, X, Y or X+Y.
- Look Up/Down Limit sliders and optional tilt reset with L+R.
- Independent **ZL / ZR / L / R** actions: Off, Attack, Menu, Camera Reset, **Gyro Look**, Camera Left or Camera Right.
- **Gyro Look** (default on ZL): hold to free-look around using the 3DS gyroscope (yaw + pitch) with automatic stillness calibration; smoothly springs back when released.
- **Mirrored Shoulder Camera**: press **D-pad Left** for the standard left-side camera perspectives, or **D-pad Right** for right-side mirrored perspectives (works both outdoors and indoors).
- Defaults: ZL = Gyro Look, ZR = Attack, L = Camera Left, R = Camera Right.

### Audio

Adjust music, sound effects and voice volume using the game's own sliders.

### Gameplay (SMT IV: Apocalypse Backports)

All gameplay mechanics are toggleable individually (`Original` / `Apocalypse` or `Off` / `On`) and default to Original SMT IV:

- **Hama / Mudo**: Apocalypse-style Light/Dark damage skills; adds an instant-kill bonus only when the caster is Smirking.
- **Smirk**: Removes defender Smirk's 85% dodge and crit/weakness immunity, strips defender Smirk immediately on a weakness hit or Dekaja, lets attacker Smirk pierce Resist/Null/Drain, and grants **+50% Healing** and **+50% Ailment infliction** while Smirking.
- **Strength Phys**: Fixes Physical skills to scale with Strength (`St + 0.5×Dx`) while keeping Gun skills scaled with Dexterity (`Dx + 0.5×St`).
- **Negotiation**: Fairer demon negotiation rates with fewer random flee/cheat outcomes and ambushes.
- **App Costs**: Halves all Gauntlet App Point costs (live-toggleable).
- **Passive Estoma**: Walking into lower-level non-event enemies banishes them automatically while Estoma Sword is active.
- **Free Charon Revive**: Revive at the River Styx for 0 Macca.

### Difficulty (`Y → Burroughs → Difficulty`)

Adds **SMT IV: Apocalypse**'s **War** and **Apocalypse** difficulty tiers directly into Burroughs' native **Difficulty** selector alongside **Fellow**, **Prentice**, and **Master** (using IV:A's damage, accuracy, ailment, Smirk, escape, and 1× Compendium multipliers).

### Partner Selector (`Y → Party → Partner`)

Choose your active battle partner (**Jonathan**, **Walter**, or **Isabeau**) from a native Party-styled selector:
- Press **A** on an in-party partner to lock them in.
- Press **Y** (`Cancel`) to fight solo with **None** (no battle partner in normal fights).
- Press **X** (`Auto`) to return to original random partner selection.
- Press **L / R** to switch between Status (level, HP/MP, affinities, stats, power) and Skills on the top screen.

### 10 Save Slots (5 Pages × 2 Slots)

Extends both the **Title Load** screen and in-game **Burroughs Save / Load** menu from 2 slots to **10 slots** across 5 pages:
- Press **L / R** (or tap `[L]` / `[R]` on the bottom bar) to switch pages (`Page 1/5`..`Page 5/5` shown in the top-right bar).
- **Page 1 (Slots 1–2)** stays on the game's original `savedata:` archive untouched.
- **Pages 2–5 (Slots 3–10)** are stored on your SD card at `luma/titles/<title-id>/sdds4game03.sav`..`sdds4game10.sav`.

### Offline Add-On Content

Replaces the defunct Nintendo eShop **Add-On Content** menu on the title screen with an offline viewer that reads your locally installed DLC directly via 3DS FS IPC, displaying each installed add-on's name, category, description, and block size without requiring an internet connection.

### Saving

Graphics, control, gameplay and partner settings are saved to:

```text
luma/titles/<title-id>/settings.dat
```

Settings save automatically and load when you start the game. Audio settings use
the game's own save system. To reset graphics and controls, close the game and
delete `settings.dat`. This does not affect your game saves.

## Build from source

Requires Python 3, Pillow, devkitARM and your own decrypted game files.
See the [build instructions](docs/BUILDING.txt).

## Credits and license

- [navewave/smt4-60fps-patch](https://github.com/navewave/smt4-60fps-patch): 60 FPS interpolation and camera code (MIT license).
- gking53: published [Ghosting/Bloom fixes](https://gbatemp.net/threads/shin-megami-tensei-iv-and-iv-a-ghosting-fix.684175/).

See [detailed credits](docs/EFFECT_OPTIONS_CREDITS.txt) and the
[upstream MIT license](vendor/smt4-60fps-patch-master/LICENSE).
Project code is available under the [MIT license](LICENSE).

## AI Disclosure

This project was developed with AI assistance for reverse engineering, ARM/C patch implementation, automated emulation testing, and documentation, directed and tested on real hardware by me. Ű~Ű
