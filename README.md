# SMT IV Highres Options

Display and control options for the **European release of Shin Megami Tensei IV**.

Title ID: `0004000000141C00`.

Open **Settings** from Burroughs or the title screen to access Graphics, Controls
and Audio. Changes take effect immediately, and your settings are saved automatically.

## Install

1. Download the patch ZIP from [Releases](https://github.com/Raihwy3/smt-iv-highres-options/releases).
2. Copy its `luma` folder to the root of your SD card, replacing **both** included files:
   - `luma/titles/0004000000141C00/code.ips`
   - `luma/titles/0004000000141C00/exheader.bin`
3. Turn on **Enable game patching** in Luma3DS, then restart the game.

Both files are required. No game artwork or fonts are bundled; the patch uses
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

C-stick and ZL/ZR options use the extra controls on New Nintendo 3DS models.

- C-stick camera control, with optional vertical movement.
- Horizontal and vertical sensitivity sliders.
- Invert Camera: Off, X, Y or X+Y.
- Look Up/Down Limit sliders and optional tilt reset with L+R.
- Independent ZL/ZR actions: Off, Attack, Menu or Camera Reset.
- Default ZL: Off. Default ZR: Attack.

### Audio

Adjust music, sound effects and voice volume using the game's own sliders.

### Saving

Graphics and control settings are saved to:

```text
luma/titles/0004000000141C00/settings.dat
```

Settings save automatically and load when you start the game. Audio settings use
the game's own save system. To reset graphics and controls, close the game and
delete `settings.dat`. This does not affect your game saves.

## Build from source

Requires Python 3, Pillow, devkitARM and your own decrypted EU game extraction.
See the [build instructions](docs/BUILDING.txt).

## Credits and license

- [navewave/smt4-60fps-patch](https://github.com/navewave/smt4-60fps-patch): 60 FPS interpolation and camera code (MIT license).
- gking53: published [Ghosting/Bloom fixes](https://gbatemp.net/threads/shin-megami-tensei-iv-and-iv-a-ghosting-fix.684175/).

See [detailed credits](docs/EFFECT_OPTIONS_CREDITS.txt) and the
[upstream MIT license](vendor/smt4-60fps-patch-master/LICENSE).
Project code is available under the [MIT license](LICENSE).
