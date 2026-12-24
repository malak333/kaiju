# Kaiju

A giant-monster brawler in a city that stays wrecked, made in Unreal Engine 5.9. Golem, a 50 m stone giant, fights
Fenrir, a wolf 30 m tall at the shoulder.

This is an original game. Its monsters come from public-domain mythology, and its city, art and sound are its own.

## Where it stands

Early prototype, in gray boxes. You can move both monsters, hit, launch and ram on a test street. The question it is there to
answer is: **does the weight feel right?** Breaking buildings and the city come after that.

## Play it

After building, run `Scripts\Play.bat`. Alt+Enter switches to full screen and Alt+F4 quits.

| | Keyboard and mouse | Xbox controller | PlayStation controller |
|---|---|---|---|
| Move | WASD | Left stick | Left stick |
| Look | Mouse | Right stick | Right stick |
| Sprint | Left Shift | Right trigger | R2 |
| Light attack | Left button | X | Square |
| Heavy attack | Right button | Y | Triangle |
| Change monster | Tab | View | Share |
| Start over | R | | |

PlayStation controllers need Microsoft GameInput. If yours does nothing, run `winget install Microsoft.GameInput`.

Fenrir's sprint builds through three gears. From the second one, running into Golem launches him.

## Build it

You need Windows, Unreal Engine 5.9, Visual Studio 2022 (17.14) C++ tools and Git LFS.

1. Clone the repository.
2. Right-click `Kaiju.uproject` and choose **Generate Visual Studio project files**.
3. Open `Kaiju.uproject` and let it compile.

If Unreal is not in `E:\UE_5.9`, set the environment variable `UE` to its folder for the scripts.

## Scripts

- `Scripts\Play.bat` plays the prototype.
- `Scripts\Test.bat` runs the automatic tests. `Scripts\Test.bat Kaiju.Rules` runs one group.
- `Scripts/shoot.sh` takes a picture of the running game after a number of seconds.
- `Scripts/make_materials.py` and `Scripts/make_content.py` make the materials, test maps and starting numbers inside Unreal.

The numbers that decide how the monsters feel are in `Content/Monsters/DA_Golem` and `DA_Fenrir`.

## Rules for this repository

- One set of rules in C++ decides every hit and every falling building. Effects only react to those decisions.
- Only files that may be shared publicly go in. Anything else stays in `Content/LocalOnly/`, which Git ignores.
