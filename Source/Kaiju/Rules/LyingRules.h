#pragma once

#include "Rules/BuildingRules.h"

/** Something solid beside a lying body. Metres. */
struct FLyingWall
{
	FFootprint Print;
	/** Height of its top in the world */
	double Top = 1e9;
};

/** A body on the ground or on its way there: places all along its bones, and how much of it there is around them. Metres. */
struct FLyingBody
{
	TArray<FVector> Trunk;
	TArray<FVector> Arms;
	/** It comes round about this. */
	FVector2D Middle = FVector2D::ZeroVector;
	double Flesh = 3.0;

	/** All of its places that are lower than this */
	KAIJU_API TArray<FVector> Below(double Height) const;
};

namespace KaijuRules
{
	/** Where a blow lands: on the skin of a body, next to whatever of the attacker reaches furthest towards it. Thick is from its spine to its skin. */
	KAIJU_API FVector LandsAt(const FLyingBody& Attacker, const FLyingBody& Body, double Thick);
}

/** The way out for a body that came down half inside of walls. */
namespace KaijuRules
{
	/** Metres that the worst of it is in there */
	KAIJU_API double DeepIn(const FLyingBody& Body, TConstArrayView<FLyingWall> Walls);

	/** Where it has to slide when it has come round this far, in degrees. Between two walls that are too near it ends up in the middle. */
	KAIJU_API FVector2D SlideOutOf(const FLyingBody& Body, TConstArrayView<FLyingWall> Walls, double Turn);

	/**
	 * How far it should come round, in degrees: not at all if it only has to slide a little, and until it lies along the street if
	 * that is too narrow to lie across. If there is no room even so, better an arm in the wall than its head. Turning is how far it
	 * was still coming round, so it doesn't change its mind on the way. In flight it can't slide, only meet the wall with its flank.
	 */
	KAIJU_API double TurnOutOf(const FLyingBody& Body, TConstArrayView<FLyingWall> Walls, double Turning, bool bFlies = false);
}
