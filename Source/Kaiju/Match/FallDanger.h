#pragma once

#include "CoreMinimal.h"

class AActor;
class ADestructibleBuilding;
class UWorld;

/** A building is on its way down onto a place. Metres and seconds. */
struct FFallDanger
{
	const ADestructibleBuilding* Building = nullptr;
	/** Until it would hit something this tall standing there */
	double TimeLeft = 0.0;
	/** The shortest way out from under it, one long, and how far that is */
	FVector2D WayOut = FVector2D(1.0, 0.0);
	double Distance = 0.0;

	explicit operator bool() const { return Building != nullptr; }
};

namespace KaijuFalls
{
	/** The next building that will come down on a body of this size standing at a place, if any. What already hit Who, or spares it, is none. */
	KAIJU_API FFallDanger DangerAt(const UWorld& World, const FVector2D& At, double Radius, double Height, const AActor* Who = nullptr);

	/** Whether a building that is tipped over in this direction would come down on a place. */
	KAIJU_API bool WouldCover(const ADestructibleBuilding& Building, const FVector2D& Direction, const FVector2D& At, double Margin);
}
