#pragma once

#include "CoreMinimal.h"

class AMonsterCharacter;
class UWorld;
struct FMinimalViewInfo;

/** Who the camera looks at when it doesn't follow a player's own monster. */
enum class EMatchView : uint8
{
	/** Every player sees their own monster. */
	Own,
	/** Round the city, and past both monsters */
	Title,
	/** One of them, with room for a menu on the left */
	Golem,
	Fenrir,
	/** Both, one after the other, and then their players' own view */
	Intro,
	/** The loser going down */
	Knockout,
	Result
};

/** The places a camera can stand in the match's own scenes. Looks for free ones once, when a scene starts. */
class KAIJU_API FMatchShots
{
public:
	void Start(const UWorld& World, EMatchView InView, const AMonsterCharacter* const (&Monsters)[2], int32 Winner);
	void Advance(double Dt);
	EMatchView GetView() const { return View; }
	double GetTime() const { return Time; }
	/** Someone who has to be seen whatever stands in the way: the loser going down, the winner afterwards. Otherwise nobody. */
	const AMonsterCharacter* GetFocus() const { return View == EMatchView::Knockout || View == EMatchView::Result ? Last.Who.Get() : nullptr; }

	/** False if everyone sees their own monster right now. Fade is how far the picture is black. */
	bool Look(FMinimalViewInfo& Out, double& Fade) const;

	/** During the intro: which monster is shown, and how far its shot has come, 0 to 1. */
	int32 IntroMonster() const;
	double IntroShare() const;

private:
	/** Where a camera would like to be: this far to either side of a way, and this much more or less doesn't matter. Degrees. */
	struct FSide
	{
		double Yaw = 0.0;
		double Aside = 0.0;
		double Free = 0.0;
	};
	static FSide BestSide(const AMonsterCharacter& Who);

	/** A slow walk along a part of a circle round someone. Metres and degrees. */
	struct FArc
	{
		TWeakObjectPtr<const AMonsterCharacter> Who;
		/** Someone who is still flying is awaited here, where it will come to rest. Otherwise the camera goes where its feet go. */
		TOptional<FVector> Awaits;
		double Yaw = 0.0;
		double Swing = 0.0;
		double Distance = 100.0;
		/** How much wider the lens has to be because there is no room to stand further back */
		double Wider = 1.0;
		double Height = 10.0;
		double AimHeight = 25.0;
		/** From the feet to the middle of the body, where it is heading */
		double AimAhead = 0.0;
	};

	FArc FindArc(const UWorld& World, const AMonsterCharacter* Who, const FVector& Feet, double Far, const FSide& Side, double Up = 0.16, const AMonsterCharacter* Other = nullptr, bool bLies = false) const;
	FArc FindFall(const UWorld& World, const AMonsterCharacter* Loser, const FVector& Rest, double Yaw, const AMonsterCharacter* Winner) const;
	void FindFlight(const UWorld& World, const AMonsterCharacter* const (&Monsters)[2]);
	/** Where the camera stands, seen from the feet it goes round. Share runs from 0 to 1 along the arc. */
	static FVector StandsAt(const FArc& Arc, double Share, double Closer);
	/** Aside turns the view, so that the monster stands beside the middle. */
	void LookAlong(const FArc& Arc, double Share, double Closer, double Aside, FMinimalViewInfo& Out) const;
	void LookFromAbove(double Turn, FMinimalViewInfo& Out) const;
	/** Tilts and widens the view as far as it takes to have the head of someone who stands in the picture in it too. */
	static void TakeIn(const AMonsterCharacter* Who, double Share, FMinimalViewInfo& Out);

	EMatchView View = EMatchView::Own;
	double Time = 0.0;
	FArc Arcs[2];
	FArc Last;
	/** Whoever is still standing when the other one goes down */
	TWeakObjectPtr<const AMonsterCharacter> Winning;

	static constexpr int32 FlightPoints = 48;
	FVector2D Center = FVector2D::ZeroVector;
	double Radius = 260.0;
	double Ground = 0.0;
	/** Above everything it passes */
	double Heights[FlightPoints] = {};
};
