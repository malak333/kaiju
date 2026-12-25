# Kaiju

![Golem lifts a fist against Fenrir between the towers of New York](Docs/golem-and-fenrir.jpg)

A giant-monster brawler in a city that stays wrecked, made in Unreal Engine 5.9. Golem, a 50 m stone giant, fights
Fenrir, a wolf 30 m tall at the shoulder.

This is an original game. Its monsters come from public-domain mythology, and its city, art and sound are its own.

## Where it stands

The first level can be played from start to finish: Golem against Fenrir in New York, alone against the computer or with two
players on one screen. Buildings crack, lean, fall and stay down.

A match is one long fight, about four to six minutes. Until 3:33 a monster that runs out of health gets up again, enraged and with
a quarter of its health, and its rival's ultimate is full. A storm builds up on the way there, and once it has arrived the next
knockout is final.

## Play it

After building, run `Scripts\Play.bat`. Alt+Enter switches to full screen, which the game remembers, and Alt+F4 quits. Switching
to another window pauses the fight.

| | Keyboard and mouse | Xbox controller | PlayStation controller | Golem | Fenrir |
|---|---|---|---|---|---|
| Move | WASD | Left stick | Left stick | | |
| Look | Mouse | Right stick | Right stick | | |
| Run | Left Shift | RT | R2 | | Three gears, one after the other |
| Light | Left button | X | Square | Stone jabs | Snapping bites |
| Heavy | Right button | Y | Triangle | Wrecking arm (hold for more) | Shoulder check |
| Guard | Left Ctrl or C | B | Circle | Brace (hold) | Sidestep |
| Grab | E | LB | L1 | Hurl | Drag |
| Travel | Space | A | Cross | Avalanche | Wall kick |
| Signature | F | RB | R1 | Rebuild (at a pile of rubble) | Pounce |
| Ultimate | Q | LT | L2 | Landslide | Unchained |
| Keep the rival in view | T or middle button | Press right stick | R3 | | |
| Pause | Esc or P | Menu | Options | | |

The ultimate fills up as you deal and take damage. Every move and what it is for is also in the game, under **Controls**.
The view keeps the rival in sight by itself until you switch that off.

For two players, choose **Second player** as the opponent. One plays with keyboard and mouse and the other with a controller,
or both with controllers.

PlayStation controllers need Microsoft GameInput. If yours does nothing, run `winget install Microsoft.GameInput`.

## Build it

You need Windows, Unreal Engine 5.9, Visual Studio 2022 (17.14) C++ tools and Git LFS.

1. Clone the repository.
2. Right-click `Kaiju.uproject` and choose **Generate Visual Studio project files**.
3. Open `Kaiju.uproject` and let it compile.

If Unreal is not in `E:\UE_5.9`, set the environment variable `UE` to its folder for the scripts.

## Scripts

- `Scripts\Play.bat` plays the game. `-KaijuFight=Fenrir,Computer,7` goes straight into a fight against level 7, and
  `-KaijuFight=Golem,Player` into one for two.
- `Scripts\Test.bat` runs the automatic tests. `Scripts\Test.bat Kaiju.Rules` runs one group.

The rest are for Git Bash:

- `Scripts/build.sh` compiles, and `Scripts/test_all.sh` runs all tests in two halves at once.
- `Scripts/bots.sh 8,8 10` lets the computer fight itself ten times, quickly and without a picture, and sums up how it went.
- `Scripts/shoot.sh` takes pictures of the running game, and `Scripts/record.sh` records its sound.
- `Scripts/run_py.sh <script>` runs one of these inside Unreal, in this order:

| Script | Makes |
|---|---|
| `make_materials.py` | The materials of the monsters and the gym |
| `make_content.py` | The monsters' starting numbers and `L_Gym`, a small test street |
| `make_art.py` | The monsters' models, textures, sounds and effects |
| `make_city.py` | The city's materials, breakable buildings, props and sounds |
| `make_map.py` | `L_NewYork`. It builds the level anew, so changes made in the editor are lost |
| `make_match.py` | The match's rules, the computer's skill and the sounds around a fight |

What can be tuned without code:

| Data | Decides |
|---|---|
| `Content/Monsters/DA_Golem`, `DA_Fenrir` | How the monsters move, fight and are filmed |
| `Content/City/DA_City` | How buildings break and what the weather does |
| `Content/Match/DA_Match` | The clock, the storm and the computer opponent |
| `Content/Effects/DA_Effects` | Dust, hits and their sounds |

## Skip the menu

Add these after `Scripts\Play.bat`:

- `-KaijuFight=Golem,Computer,7` starts a fight against level 7 at once. `-KaijuFight=Fenrir,Player` first asks who holds the second controller.
- `-KaijuTitle` always starts with the title.
- `-ExecCmds="KaijuView 90 80"`, or any other command that starts with Kaiju, starts free play without a match.

Every match adds a line to `Saved/Logs/Matches.csv`. In the console, `KaijuDebug` shows numbers, `KaijuClock 212` sets the clock,
`KaijuWound Golem 1000` takes health, and `KaijuHold W` with `KaijuLetGo W` press real keys. `KaijuPadHold 1 Gamepad_FaceButton_Left`
with `KaijuPadLetGo` do the same on the second controller, and `KaijuPadCable 1 0` pulls it out.

## Models, movement and sound

Everything is made by the scripts in `Scripts/art`, from nothing: no downloads, no scans, no recordings. They write to
`Art/Generated/`, which Git ignores, and the scripts above bring the result into Unreal.

| Script | Run it with | Makes |
|---|---|---|
| `make_golem.py`, `make_fenrir.py` | Blender 5.3: `blender -b --factory-startup -P Scripts/art/make_golem.py` | The two models and their textures |
| `make_city_low.py`, `make_city_mid.py`, `make_city_towers.py` | Blender | The buildings, each whole, damaged and in two halves, and the skyline |
| `make_city_props.py` | Blender | Vehicles, street furniture, trees, the park's rock and the docks |
| `make_city_edges.py` | Blender, after the scripts above | Where the map ends: the anchorage of the bridge, wreckage across the streets, piers and a ferry |
| `make_city_textures.py`, `make_city_green.py` | Python with NumPy and Pillow | Brick, stone, glass, asphalt and the rest of the city's surfaces; bark and leaves |
| `make_sounds.py`, `make_city_sounds.py`, `make_match_sounds.py` | Python with NumPy | Every sound, and the music |
| `make_dust.py`, `make_cracks.py`, `make_spray.py`, `make_fire.py` | Python with NumPy and Pillow | Dust and grit, broken asphalt, the water giants throw up, and the flames of burning floors |
| `make_splash.py` | Python with NumPy and Pillow | The start-up picture and the icon, out of two pictures from the game |

There are no animation clips. `Source/Kaiju/Body` works out every frame from how the monster really moves: each foot is pinned to
the street until it steps, which is why feet don't slide. To use another model, set `Mesh` in the monster's data asset; its bones
need the names listed there.

## Rules for this repository

- One set of rules in C++ decides every hit and every falling building. Effects only react to those decisions.
- Only files that may be shared publicly go in. Anything else stays in `Content/LocalOnly/`, which Git ignores.
