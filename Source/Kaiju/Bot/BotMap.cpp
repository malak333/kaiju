#include "Bot/BotMap.h"
#include "Algo/Reverse.h"
#include "City/DestructibleBuilding.h"
#include "City/KaijuCitySubsystem.h"
#include "City/RubblePile.h"
#include "Components/PrimitiveComponent.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerStart.h"
#include "KaijuUnits.h"
#include "Monster/MonsterCharacter.h"

namespace
{
	/** Anything lower doesn't stop a monster, and anything wider is ground, not an obstacle. Metres. */
	constexpr double LowestWall = 9.0;
	constexpr double WidestThing = 220.0;
	constexpr double MostMap = 1400.0;
	/** Ground this far below the starts is water or nothing. */
	constexpr double Drop = 4.0;

	FFootprint FootprintOf(const UPrimitiveComponent& Thing)
	{
		// Its own box, turned the way it stands.
		const FBoxSphereBounds Own = Thing.CalcBounds(FTransform(Thing.GetComponentScale()));
		FFootprint Out;
		Out.Yaw = Thing.GetComponentRotation().Yaw;
		Out.Half = FVector2D(Own.BoxExtent) / Kaiju::Metre;
		Out.Center = FVector2D(Thing.GetComponentTransform().TransformPositionNoScale(Own.Origin)) / Kaiju::Metre;
		return Out;
	}
}

FIntPoint FBotMap::CellOf(const FVector2D& Place) const
{
	return FIntPoint(FMath::Clamp(FMath::FloorToInt((Place.X - Low.X) / Cell), 0, Wide - 1), FMath::Clamp(FMath::FloorToInt((Place.Y - Low.Y) / Cell), 0, Deep - 1));
}

void FBotMap::Survey(const UWorld& World, const FBotWalker& InWalker)
{
	Walker = InWalker;
	Fixed.Reset();
	FixedRubble.Reset();
	FBox2D All(ForceInit);
	double Level = 0.0;
	for (TActorIterator<APlayerStart> It(&World); It; ++It)
	{
		All += FVector2D(It->GetActorLocation()) / Kaiju::Metre;
		Level = It->GetActorLocation().Z / Kaiju::Metre;
	}
	for (TActorIterator<AMonsterCharacter> It(&World); It; ++It)
	{
		All += FVector2D(It->GetFeet()) / Kaiju::Metre;
		Level = It->GetFeet().Z / Kaiju::Metre;
	}
	for (TActorIterator<AActor> It(&World); It; ++It)
	{
		if (It->IsA<ADestructibleBuilding>() || It->IsA<ARubblePile>())
		{
			continue;
		}
		It->ForEachComponent<UPrimitiveComponent>(false, [&](const UPrimitiveComponent* Thing)
		{
			const ECollisionChannel Type = Thing->GetCollisionObjectType();
			if (!Thing->IsQueryCollisionEnabled() || (Type != ECC_Building && Type != ECC_Rubble && Type != ECC_WorldStatic)
				|| Thing->GetCollisionResponseToChannel(ECC_Pawn) != ECR_Block)
			{
				return;
			}
			const FFootprint Footprint = FootprintOf(*Thing);
			const double Top = (Thing->Bounds.Origin.Z + Thing->Bounds.BoxExtent.Z) / Kaiju::Metre - Level;
			const double Bottom = (Thing->Bounds.Origin.Z - Thing->Bounds.BoxExtent.Z) / Kaiju::Metre - Level;
			if (Type == ECC_Rubble)
			{
				FixedRubble.Add(Footprint);
			}
			// A wall may be as long as it likes; a floor is wide both ways.
			else if (Top > LowestWall && Bottom < Walker.Height * 0.8 && Footprint.Half.GetMin() * 2.0 < WidestThing)
			{
				Fixed.Add(Footprint);
				All += Footprint.Center;
			}
		});
	}
	if (const UKaijuCitySubsystem* City = World.GetSubsystem<UKaijuCitySubsystem>())
	{
		for (const ADestructibleBuilding* Building : City->GetBuildings())
		{
			if (Building)
			{
				All += Building->GetFootprint().Center;
			}
		}
	}
	if (!All.bIsValid)
	{
		All += FVector2D::ZeroVector;
	}
	All = All.ExpandBy(90.0);
	const FVector2D Size(FMath::Min(All.GetSize().X, MostMap), FMath::Min(All.GetSize().Y, MostMap));
	Low = All.GetCenter() - Size * 0.5;
	Wide = FMath::Max(1, FMath::CeilToInt(Size.X / Cell));
	Deep = FMath::Max(1, FMath::CeilToInt(Size.Y / Cell));

	Ground.Init(Plain, Wide * Deep);
	const FCollisionObjectQueryParams Types(ECC_WorldStatic);
	for (int32 Y = 0; Y < Deep; ++Y)
	{
		for (int32 X = 0; X < Wide; ++X)
		{
			const FVector Place(MiddleOf(FIntPoint(X, Y)), Level);
			FHitResult Hit;
			if (!World.LineTraceSingleByObjectType(Hit, (Place + FVector(0, 0, 60)) * Kaiju::Metre, (Place - FVector(0, 0, Drop)) * Kaiju::Metre, Types))
			{
				Ground[At(X, Y)] = Blocked;
			}
		}
	}
	for (const FFootprint& One : FixedRubble)
	{
		Paint(Ground, One, FMath::Clamp(FMath::RoundToInt(Walker.RubbleCost * Plain), 1, 250), Plain);
	}
	for (const FFootprint& One : Fixed)
	{
		Paint(Ground, One, Blocked, Plain * 2);
	}
	Refresh(World);
}

void FBotMap::Paint(TArray<uint8>& To, const FFootprint& Footprint, uint8 Inside, uint8 Near) const
{
	// Blocked as far as the body is wide, and a little dearer for one more step, so ways keep to the middle of a street.
	const double Reach = Walker.Radius + (Inside == Plain ? 0.0 : 1.0);
	const double Wider = Reach + Cell;
	const FVector2D Half(Footprint.HalfAlong(FVector2D(1, 0)) + Wider, Footprint.HalfAlong(FVector2D(0, 1)) + Wider);
	if (Footprint.Center.X + Half.X < Low.X || Footprint.Center.Y + Half.Y < Low.Y || Footprint.Center.X - Half.X > Low.X + Wide * Cell || Footprint.Center.Y - Half.Y > Low.Y + Deep * Cell)
	{
		return;
	}
	const FIntPoint From = CellOf(Footprint.Center - Half);
	const FIntPoint Until = CellOf(Footprint.Center + Half);
	for (int32 Y = From.Y; Y <= Until.Y; ++Y)
	{
		for (int32 X = From.X; X <= Until.X; ++X)
		{
			const double Away = Footprint.Distance(MiddleOf(FIntPoint(X, Y)));
			uint8& Cost = To[At(X, Y)];
			Cost = FMath::Max(Cost, Away < Reach ? Inside : Away < Wider ? Near : Plain);
		}
	}
}

void FBotMap::Refresh(const UWorld& World)
{
	Cells = Ground;
	const UKaijuCitySubsystem* City = World.GetSubsystem<UKaijuCitySubsystem>();
	if (!City)
	{
		return;
	}
	const auto Times = [](double Share) { return (uint8)FMath::Clamp(FMath::RoundToInt(Share * Plain), 1, 250); };
	for (const ARubblePile* Pile : City->GetPiles())
	{
		if (Pile)
		{
			FFootprint Footprint;
			Footprint.Center = FVector2D(Pile->GetActorLocation()) / Kaiju::Metre;
			Footprint.Yaw = Pile->GetActorRotation().Yaw;
			// Its edges are too low to matter, and a body only has to keep its feet off it.
			Footprint.Half = FVector2D(FMath::Max(1.0, Pile->GetSize().X * 0.5 - Walker.Radius * 0.6), FMath::Max(1.0, Pile->GetSize().Y * 0.5 - Walker.Radius * 0.6));
			Paint(Cells, Footprint, Times(Walker.RubbleCost), Plain);
		}
	}
	for (const ADestructibleBuilding* Building : City->GetBuildings())
	{
		if (!Building)
		{
			continue;
		}
		if (Building->GetState() == EBuildingState::Falling || Building->GetState() == EBuildingState::Leaning)
		{
			const FFallingPiece& Piece = Building->GetPiece();
			FFootprint Strip;
			Strip.Yaw = FMath::RadiansToDegrees(FMath::Atan2(Piece.Direction.Y, Piece.Direction.X));
			Strip.Half = FVector2D(Piece.Reach() * 0.5, Piece.HalfWidth);
			Strip.Center = Piece.Hinge + Piece.Direction * Piece.Reach() * 0.5;
			Paint(Cells, Strip, Times(Building->GetState() == EBuildingState::Falling ? 12.0 : 2.0), Plain);
		}
		if (Building->IsSolid())
		{
			const bool bWeak = Building->GetClassOf() == EBuildingClass::Weak && Building->IsStanding();
			Paint(Cells, Building->GetFootprint(), bWeak ? Times(Walker.WeakCost) : Blocked, Plain * 2);
		}
	}
}

bool FBotMap::IsFree(const FVector2D& Place) const
{
	if (!IsReady() || Place.X < Low.X || Place.Y < Low.Y || Place.X > Low.X + Wide * Cell || Place.Y > Low.Y + Deep * Cell)
	{
		return false;
	}
	const FIntPoint Here = CellOf(Place);
	return Cells[At(Here.X, Here.Y)] != Blocked;
}

FVector2D FBotMap::NearestFree(const FVector2D& Place) const
{
	const FIntPoint Here = CellOf(Place);
	if (Cells[At(Here.X, Here.Y)] != Blocked)
	{
		return Place;
	}
	FVector2D Best = Place;
	double Nearest = TNumericLimits<double>::Max();
	for (int32 Ring = 1; Ring < 14 && Nearest == TNumericLimits<double>::Max(); ++Ring)
	{
		for (int32 Y = FMath::Max(0, Here.Y - Ring); Y <= FMath::Min(Deep - 1, Here.Y + Ring); ++Y)
		{
			for (int32 X = FMath::Max(0, Here.X - Ring); X <= FMath::Min(Wide - 1, Here.X + Ring); ++X)
			{
				const FVector2D Middle = MiddleOf(FIntPoint(X, Y));
				const double Away = FVector2D::DistSquared(Middle, Place);
				if (Cells[At(X, Y)] != Blocked && Away < Nearest)
				{
					Nearest = Away;
					Best = Middle;
				}
			}
		}
	}
	return Best;
}

bool FBotMap::IsClear(const FVector2D& From, const FVector2D& To, bool bBare) const
{
	const double Length = FVector2D::Distance(From, To);
	const int32 Steps = FMath::Max(1, FMath::CeilToInt(Length / (Cell * 0.5)));
	for (int32 I = 0; I <= Steps; ++I)
	{
		const FIntPoint Here = CellOf(FMath::Lerp(From, To, (double)I / Steps));
		const uint8 Cost = Cells[At(Here.X, Here.Y)];
		if (Cost == Blocked || Cost > (bBare ? Plain * 2 : 240))
		{
			return false;
		}
	}
	return true;
}

double FBotMap::RoomTowards(const FVector2D& From, const FVector2D& Way, double Most) const
{
	// Whoever leans against a wall is in a blocked cell, but can still go along it.
	const FVector2D Start = NearestFree(From);
	const double Rubble = Walker.RubbleCost * Plain;
	for (double Gone = 0.0; Gone < Most; Gone += Cell * 0.5)
	{
		const FVector2D Place = Start + Way * Gone;
		const FIntPoint Here = CellOf(Place);
		if (!IsFree(Place) || Cells[At(Here.X, Here.Y)] > FMath::Max(Rubble, Plain * 2.0) + 0.5)
		{
			return Gone;
		}
	}
	return Most;
}

bool FBotMap::FindWay(const FVector2D& From, const FVector2D& To, TArray<FVector2D>& Out) const
{
	Out.Reset();
	if (!IsReady())
	{
		return false;
	}
	const FIntPoint Start = CellOf(NearestFree(From));
	const FIntPoint End = CellOf(NearestFree(To));
	const int32 Goal = At(End.X, End.Y);
	Reached.Init(TNumericLimits<float>::Max(), Cells.Num());
	CameFrom.Init(INDEX_NONE, Cells.Num());
	Open.Reset();
	const auto Ahead = [&End](int32 X, int32 Y)
	{
		const float Dx = FMath::Abs(X - End.X), Dy = FMath::Abs(Y - End.Y);
		return FMath::Max(Dx, Dy) + 0.414f * FMath::Min(Dx, Dy);
	};
	const auto Sooner = [](const TPair<float, int32>& A, const TPair<float, int32>& B) { return A.Key < B.Key; };
	Reached[At(Start.X, Start.Y)] = 0.f;
	Open.HeapPush(TPair<float, int32>(0.f, At(Start.X, Start.Y)), Sooner);
	while (!Open.IsEmpty())
	{
		TPair<float, int32> Next;
		Open.HeapPop(Next, Sooner, EAllowShrinking::No);
		const int32 Here = Next.Value;
		if (Here == Goal)
		{
			break;
		}
		const int32 X = Here % Wide, Y = Here / Wide;
		if (Next.Key > Reached[Here] + Ahead(X, Y) + 0.01f)
		{
			continue;
		}
		for (int32 Dy = -1; Dy <= 1; ++Dy)
		{
			for (int32 Dx = -1; Dx <= 1; ++Dx)
			{
				const int32 Nx = X + Dx, Ny = Y + Dy;
				if ((Dx == 0 && Dy == 0) || Nx < 0 || Ny < 0 || Nx >= Wide || Ny >= Deep || Cells[At(Nx, Ny)] == Blocked)
				{
					continue;
				}
				// Never through the gap between two corners.
				if (Dx != 0 && Dy != 0 && (Cells[At(Nx, Y)] == Blocked || Cells[At(X, Ny)] == Blocked))
				{
					continue;
				}
				const float Cost = Reached[Here] + (Dx != 0 && Dy != 0 ? 1.414f : 1.f) * Cells[At(Nx, Ny)] / (float)Plain;
				if (Cost < Reached[At(Nx, Ny)])
				{
					Reached[At(Nx, Ny)] = Cost;
					CameFrom[At(Nx, Ny)] = Here;
					Open.HeapPush(TPair<float, int32>(Cost + Ahead(Nx, Ny), At(Nx, Ny)), Sooner);
				}
			}
		}
	}
	if (Reached[Goal] == TNumericLimits<float>::Max())
	{
		return false;
	}

	for (int32 Here = Goal; Here != INDEX_NONE; Here = CameFrom[Here])
	{
		Out.Add(MiddleOf(FIntPoint(Here % Wide, Here / Wide)));
	}
	Algo::Reverse(Out);
	// Only the corners: skip every place that can be passed in a straight line.
	int32 Kept = 0;
	for (int32 I = 0; I + 1 < Out.Num();)
	{
		int32 Next = FMath::Min(I + 1, Out.Num() - 1);
		for (int32 J = FMath::Min(Out.Num() - 1, I + 40); J > I + 1; --J)
		{
			if (IsClear(Out[I], Out[J], true))
			{
				Next = J;
				break;
			}
		}
		Out[++Kept] = Out[Next];
		I = Next;
	}
	Out.SetNum(Kept + 1, EAllowShrinking::No);
	if (Out.Num() > 1)
	{
		Out.RemoveAt(0);
	}
	return true;
}
