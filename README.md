# Kaiju

A giant-monster brawler in a city that stays wrecked, made in Unreal Engine 5.9. Golem, a 50 m stone giant, fights
Fenrir, a wolf 30 m tall at the shoulder.

This is an original game. Its monsters come from public-domain mythology, and its city, art and sound are its own.

## Where it stands

Early prototype. The project compiles, and there is nothing to play yet. The first question to answer is: **does the weight
feel right?** Movement, camera and hits come first, in gray boxes. Buildings and the city come after that.

## Build it

You need Windows, Unreal Engine 5.9, Visual Studio 2022 (17.14) C++ tools and Git LFS.

1. Clone the repository.
2. Right-click `Kaiju.uproject` and choose **Generate Visual Studio project files**.
3. Open `Kaiju.uproject` and let it compile.

## Rules for this repository

- One set of rules in C++ decides every hit and every falling building. Effects only react to those decisions.
- Only files that may be shared publicly go in. Anything else stays in `Content/LocalOnly/`, which Git ignores.
