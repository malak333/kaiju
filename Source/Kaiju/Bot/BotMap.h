#pragma once

#include "Rules/BuildingRules.h"

class UWorld;

/** What a bot thinks of the things in its way. */
struct FBotWalker
{
	/** Metres */
	double Radius = 9.0;
	double Height = 50.0;
	/** How many times as far a metre through weak buildings, over rubble, or under a falling building seems. */
	double WeakCost = 3.0;
	double RubbleCost = 1.3;
};

/**
 * The city as a coarse grid, for finding a way round buildings. It is made from their footprints, so it is right again the
 * moment one falls. Metres.
 */
class KAIJU_API FBotMap
{
public:
	/** Remembers everything that never moves. Slow: once per match. */
	void Survey(const UWorld& World, const FBotWalker& InWalker);
	/** Puts in the buildings and the rubble as they are now. */
	void Refresh(const UWorld& World);

	/**
	 * The way from here to there as a few corners, the goal last. Empty if there is none. Whoever stands inside something
	 * starts from the nearest free place.
	 */
	bool FindWay(const FVector2D& From, const FVector2D& To, TArray<FVector2D>& Out) const;
	/** Whether a monster can go straight from here to there. Bare also counts rubble and weak buildings as in the way. */
	bool IsClear(const FVector2D& From, const FVector2D& To, bool bBare) const;
	/** Metres from here in this direction until a wall is in the way, and at most so many. Rubble is no wall. */
	double RoomTowards(const FVector2D& From, const FVector2D& Way, double Most) const;
	bool IsFree(const FVector2D& At) const;
	FVector2D NearestFree(const FVector2D& At) const;

	bool IsReady() const { return Wide > 0; }
	int32 CountCells() const { return Cells.Num(); }

private:
	static constexpr double Cell = 6.0;
	/** Costs in tenths. Blocked is never entered. */
	static constexpr uint8 Blocked = 255;
	static constexpr uint8 Plain = 10;

	int32 At(int32 X, int32 Y) const { return Y * Wide + X; }
	FIntPoint CellOf(const FVector2D& Place) const;
	FVector2D MiddleOf(const FIntPoint& Place) const { return Low + FVector2D(Place.X + 0.5, Place.Y + 0.5) * Cell; }
	void Paint(TArray<uint8>& To, const FFootprint& Footprint, uint8 Inside, uint8 Near) const;

	FBotWalker Walker;
	FVector2D Low = FVector2D::ZeroVector;
	int32 Wide = 0;
	int32 Deep = 0;
	TArray<FFootprint> Fixed;
	TArray<FFootprint> FixedRubble;
	/** What never changes, and the whole of it */
	TArray<uint8> Ground;
	TArray<uint8> Cells;

	/** Kept between searches, so that a search costs no memory. */
	mutable TArray<float> Reached;
	mutable TArray<int32> CameFrom;
	mutable TArray<TPair<float, int32>> Open;
};
