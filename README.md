# Kaiju

A giant-monster brawler in a city that stays wrecked, made in Unreal Engine 5.9. Golem, a 50 m stone giant, fights
Fenrir, a wolf 30 m tall at the shoulder.

This is an original game. Its monsters come from public-domain mythology, and its city, art and sound are its own.

## Where it stands

Early prototype. You can play whole matches in New York: against the computer (Easy, Normal or Hard) or against a second player
in split screen. The city stays wrecked. The question it is there to answer is: **does the weight feel right?**

## Play it

After building, run `Scripts\Play.bat`. Alt+Enter switches to full screen and Alt+F4 quits.

| | Keyboard and mouse | Xbox controller | PlayStation controller |
|---|---|---|---|
| Move | WASD | Left stick | Left stick |
| Look | Mouse | Right stick | Right stick |
| Sprint | Left Shift | RT | R2 |
| Light attack | Left button | X | Square |
| Heavy attack | Right button | Y | Triangle |
| Guard or sidestep | Left Ctrl or C | B | Circle |
| Travel | Space | A | Cross |
| Grab | E | LB | L1 |
| Signature | F | RB | R1 |
| Ultimate | Q | LT | L2 |
| Look at the rival, on or off | Middle button or T | R3 | R3 |
| Pause | Esc or P | Menu | Options |

The clock counts up. A monster that runs out of health before 3:33 gets up again, angry. After that, whoever goes down stays down.

For two players, choose **Second player** and press a button on the second controller. With only one controller, the first player
takes the keyboard and mouse.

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

The rest are for Git Bash:

- `Scripts/build.sh` compiles, and `Scripts/test_all.sh` runs all tests in two halves at once.
- `Scripts/shoot.sh` takes pictures of the running game, and `Scripts/record.sh` records its sound.
- `Scripts/bots.sh Normal,Normal 10` lets the computer fight itself ten times without a picture and sums the fights up.
- `Scripts/run_py.sh <script>` runs one of these inside Unreal: `make_materials.py`, `make_content.py` (maps and starting numbers)
  and `make_art.py` (models, textures and sounds), in that order.

The numbers that decide how the monsters feel are in `Content/Monsters/DA_Golem` and `DA_Fenrir`. Dust and hit sounds are in
`Content/Effects/DA_Effects`.

## Skip the menu

Add these after `Scripts\Play.bat`:

- `-KaijuFight=Golem,Computer,Hard` or `-KaijuFight=Fenrir,Player` starts a fight at once.
- `-KaijuTitle` always starts with the title.
- `-ExecCmds="KaijuView 90 80"`, or any other command that starts with Kaiju, starts free play without a match.

Every match adds a line to `Saved/Logs/Matches.csv`. In the console, `KaijuDebug` shows numbers, `KaijuClock 212` sets the clock,
`KaijuWound Golem 1000` takes health, and `KaijuHold W` with `KaijuLetGo W` press real keys.

## Models, movement and sound

Everything is made by the scripts in `Scripts/art`, from nothing: no downloads, no scans, no recordings. They write to
`Art/Generated/`, which Git ignores, and `make_art.py` brings the result into Unreal.

| Script | Run it with | Makes |
|---|---|---|
| `make_golem.py`, `make_fenrir.py` | Blender 5.3: `blender -b --factory-startup -P Scripts/art/make_golem.py` | The two models and their textures |
| `make_sounds.py`, `make_dust.py` | Python with NumPy and Pillow | Every sound, the dust and the grit |

There are no animation clips. `Source/Kaiju/Body` works out every frame from how the monster really moves: each foot is pinned to
the street until it steps, which is why feet don't slide. To use another model, set `Mesh` in the monster's data asset; its bones
need the names listed there.

## Rules for this repository

- One set of rules in C++ decides every hit and every falling building. Effects only react to those decisions.
- Only files that may be shared publicly go in. Anything else stays in `Content/LocalOnly/`, which Git ignores.
