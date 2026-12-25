#include "City/StreetProps.h"
#include "Camera/PlayerCameraManager.h"
#include "City/BuildingData.h"
#include "City/CityData.h"
#include "City/DestructibleBuilding.h"
#include "City/KaijuCitySubsystem.h"
#include "Combat/KaijuCombatSubsystem.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Effects/KaijuEffects.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerController.h"
#include "KaijuUnits.h"
#include "Match/KaijuMatchSubsystem.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterData.h"
#include "Monster/MonsterMovementComponent.h"
#include "Rules/LyingRules.h"

namespace
{
	constexpr double CellSize = 20.0;
	/** Metres. Only trees and billboards are this tall. */
	constexpr double LeavesFrom = 8.9;
	constexpr double LiesAt = UE_DOUBLE_HALF_PI * 0.96;
	/** Whatever is this near to the bones of a body on the ground goes over, and this high up they are on the ground. Metres. */
	constexpr double UnderBody = 7.0;
	constexpr double BodyLow = 9.0;
	/** Metres around a player's lens that lamps and signs keep free. They come back a little further away, so nothing flickers at the border. */
	constexpr double LensRoom = 12.0;
	constexpr double LensLeaves = 15.0;
	/** A billboard is a wall: it keeps the same room free this far along the way to the player's monster. Metres. */
	constexpr double BoardAhead = 30.0;
	/** Only chimneys this near to someone's camera steam. Metres. */
	constexpr double SteamSeen = 260.0;
	constexpr double SteamEvery = 0.55;
}

AStreetProps::AStreetProps()
{
	PrimaryActorTick.bCanEverTick = true;
	// After the cameras, so nothing is in front of a lens for even one picture
	PrimaryActorTick.TickGroup = TG_PostUpdateWork;
	RootComponent = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
	RootComponent->SetMobility(EComponentMobility::Movable);
}

void AStreetProps::OnConstruction(const FTransform& Transform)
{
	Super::OnConstruction(Transform);
	Build();
}

void AStreetProps::Build()
{
	for (UInstancedStaticMeshComponent* Part : Parts)
	{
		if (Part)
		{
			Part->DestroyComponent();
		}
	}
	Parts.Reset();
	for (const FStreetPropKind& Kind : Kinds)
	{
		UInstancedStaticMeshComponent* Part = NewObject<UInstancedStaticMeshComponent>(this, NAME_None, RF_Transient);
		Part->SetMobility(EComponentMobility::Movable);
		Part->SetupAttachment(RootComponent);
		Part->SetStaticMesh(Kind.Mesh);
		if (Kind.Material)
		{
			Part->SetMaterial(0, Kind.Material);
		}
		Part->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		Part->SetGenerateOverlapEvents(false);
		Part->SetCanEverAffectNavigation(false);
		Part->SetCastShadow(Kind.bShadows);
		// Paint on the road breaks with the road.
		Part->SetReceivesDecals(Kind.Use == EStreetPropUse::Fixed);
		// Trees sway in the wind, but the shadows of all of them drawn anew in every frame would cost too much.
		Part->ShadowCacheInvalidationBehavior = EShadowCacheInvalidationBehavior::Rigid;
		Part->RegisterComponent();
		Part->AddInstances(Kind.Places, false, true);
		Parts.Add(Part);
	}
}

void AStreetProps::BeginPlay()
{
	Super::BeginPlay();
	for (int32 K = 0; K < Kinds.Num(); ++K)
	{
		if (Kinds[K].Use == EStreetPropUse::Fixed)
		{
			continue;
		}
		for (int32 I = 0; I < Kinds[K].Places.Num(); ++I)
		{
			FThing& Thing = Things.AddDefaulted_GetRef();
			Thing.Kind = K;
			Thing.Index = I;
			Thing.Place = FVector2D(Kinds[K].Places[I].GetLocation()) / Kaiju::Metre;
			Thing.bBoard = Kinds[K].Mesh && Kinds[K].Mesh->GetName().Contains(TEXT("Billboard"));
			Cells.FindOrAdd(CellOf(Thing.Place)).Add(Things.Num() - 1);
			if (Kinds[K].Use == EStreetPropUse::Steams)
			{
				Steaming.Emplace(Things.Num() - 1, Random.FRand() * SteamEvery);
			}
		}
	}
	SetActorTickEnabled(!Things.IsEmpty());
	if (Things.IsEmpty())
	{
		return;
	}
	if (UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>())
	{
		City->OnNews.AddUObject(this, &AStreetProps::Bury);
	}
	if (UKaijuCombatSubsystem* Combat = GetWorld()->GetSubsystem<UKaijuCombatSubsystem>())
	{
		Combat->OnWave.AddWeakLambda(this, [this](const FVector& Origin, double Radius)
		{
			TipAround(FVector2D(Origin) / Kaiju::Metre, Radius * 0.55, 1.6);
		});
	}
}

FIntPoint AStreetProps::CellOf(const FVector2D& Place)
{
	return FIntPoint(FMath::FloorToInt(Place.X / CellSize), FMath::FloorToInt(Place.Y / CellSize));
}

template <typename TDo>
void AStreetProps::ForNear(const FVector2D& From, double Radius, TDo&& Do)
{
	const FIntPoint Low = CellOf(From - Radius);
	const FIntPoint High = CellOf(From + Radius);
	for (int32 X = Low.X; X <= High.X; ++X)
	{
		for (int32 Y = Low.Y; Y <= High.Y; ++Y)
		{
			if (const TArray<int32>* Cell = Cells.Find(FIntPoint(X, Y)))
			{
				for (const int32 I : *Cell)
				{
					if (Things[I].bStands && FVector2D::DistSquared(Things[I].Place, From) < Radius * Radius)
					{
						Do(I);
					}
				}
			}
		}
	}
}

void AStreetProps::TipAround(const FVector2D& From, double Radius, double Speed)
{
	ForNear(From, Radius, [&](int32 I)
	{
		FThing& Thing = Things[I];
		Thing.bStands = false;
		FVector2D Out = (Thing.Place - From).GetSafeNormal();
		Out = Out.IsNearlyZero() ? FVector2D(1.0, 0.0) : Out;
		FTipping One;
		One.Thing = I;
		One.Axis = FVector::UpVector ^ FVector(Out.GetRotated(Random.FRandRange(-25.f, 25.f)), 0.0);
		One.Speed = Speed * FMath::Sqrt(8.0 / FMath::Max(1.0, (double)Kinds[Thing.Kind].Height));
		Tipping.Add(One);
	});
}

void AStreetProps::Hide(FThing& Thing)
{
	Thing.bStands = false;
	Thing.bGone = true;
	Show(Thing);
}

void AStreetProps::Show(const FThing& Thing, bool bMoves)
{
	FTransform Where = Kinds[Thing.Kind].Places[Thing.Index];
	if (Thing.bGone || Thing.bAway)
	{
		Where.SetScale3D(FVector(0.001));
		Where.AddToTranslation(FVector(0, 0, -2000.0));
	}
	else
	{
		Where.SetRotation(Thing.Lean * Where.GetRotation());
	}
	Parts[Thing.Kind]->UpdateInstanceTransform(Thing.Index, Where, true, true, !bMoves);
}

void AStreetProps::Bury(const FCityEvent& Event)
{
	if (Event.What != ECityNews::Lands && Event.What != ECityNews::Breaks && Event.What != ECityNews::Flattened)
	{
		return;
	}
	const ADestructibleBuilding* Building = Event.Building.Get();
	if (!Building)
	{
		return;
	}
	const FFallingPiece& Piece = Building->GetPiece();
	const double Reach = Event.What == ECityNews::Flattened ? 0.0 : Piece.Reach();
	const FVector2D Side(-Piece.Direction.Y, Piece.Direction.X);
	ForNear(Building->GetFootprint().Center, Reach + 60.0, [&](int32 I)
	{
		const FVector2D From = Things[I].Place - Piece.Hinge;
		const bool bUnder = (From | Piece.Direction) > -2.0 && (From | Piece.Direction) < Reach && FMath::Abs(From | Side) < Piece.HalfWidth + 2.0;
		if (bUnder || Building->GetFootprint().Distance(Things[I].Place) < 5.0)
		{
			Hide(Things[I]);
		}
	});
	for (int32 I = Tipping.Num() - 1; I >= 0; --I)
	{
		if (FThing& Thing = Things[Tipping[I].Thing]; Building->GetFootprint().Distance(Thing.Place) < 5.0)
		{
			Hide(Thing);
			Tipping.RemoveAtSwap(I);
		}
	}
}

void AStreetProps::Steam(double Dt)
{
	UKaijuEffects* Effects = GetWorld()->GetSubsystem<UKaijuEffects>();
	const UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>();
	if (!Effects || !City)
	{
		return;
	}
	for (int32 I = Steaming.Num() - 1; I >= 0; --I)
	{
		TPair<int32, double>& One = Steaming[I];
		One.Value -= Dt;
		if (!Things[One.Key].bStands)
		{
			Steaming.RemoveAtSwap(I);
			continue;
		}
		if (One.Value > 0.0 || Things[One.Key].bAway)
		{
			continue;
		}
		One.Value = SteamEvery * Random.FRandRange(0.8f, 1.2f);
		const FVector Place(Things[One.Key].Place, Kinds[Things[One.Key].Kind].Height);
		for (FConstPlayerControllerIterator It = GetWorld()->GetPlayerControllerIterator(); It; ++It)
		{
			FVector Eye;
			FRotator Way;
			It->Get()->GetPlayerViewPoint(Eye, Way);
			if (FVector::Dist(Eye / Kaiju::Metre, Place) < SteamSeen)
			{
				Effects->Burst(City->GetData().Steam, Place, 1.0, FVector(2.2, 0.8, 0.0));
				break;
			}
		}
	}
}

void AStreetProps::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	for (TActorIterator<AMonsterCharacter> It(GetWorld()); It; ++It)
	{
		if (It->GetData() && It->GetFeet().Z < 12.0 * Kaiju::Metre)
		{
			const FVector2D At = FVector2D(It->GetActorLocation()) / Kaiju::Metre;
			const FVector2D Ahead = FVector2D(It->GetActorForwardVector());
			const double Speed = FMath::Clamp(It->GetVelocity().Size2D() / Kaiju::Metre / 20.0, 0.6, 2.5);
			TipAround(At, It->GetData()->Radius, Speed);
			TipAround(At + Ahead * It->GetData()->Front * 0.8, It->GetData()->Radius * 0.7, Speed);
			if (!It->GetMonsterMovement()->GetFight().IsOnOwnFeet())
			{
				// Thrown, dragged or knocked out it comes down far beyond the space it stands in.
				for (const FVector& Bone : It->GetLying().Below(BodyLow))
				{
					TipAround(FVector2D(Bone), UnderBody, 2.2);
				}
			}
		}
	}
	for (int32 I = Tipping.Num() - 1; I >= 0; --I)
	{
		FTipping& One = Tipping[I];
		FThing& Thing = Things[One.Thing];
		const double Height = Kinds[Thing.Kind].Height;
		One.Speed += 1.5 * 9.8 / Height * FMath::Sin(One.Angle + 0.05) * DeltaTime;
		One.Angle = FMath::Min(LiesAt, One.Angle + One.Speed * DeltaTime);
		Thing.Lean = FQuat(One.Axis, One.Angle);
		if (!Thing.bAway)
		{
			Show(Thing, true);
		}
		if (One.Angle >= LiesAt)
		{
			Tipping.RemoveAtSwap(I);
		}
	}
	ClearOwnLenses();
	Steam(DeltaTime);
}

void AStreetProps::ClearOwnLenses()
{
	TArray<FLook, TInlineAllocator<2>> Looks;
	const UKaijuMatchSubsystem* Match = GetWorld()->GetSubsystem<UKaijuMatchSubsystem>();
	for (FConstPlayerControllerIterator It = GetWorld()->GetPlayerControllerIterator(); It && Match && Match->IsOwnView(); ++It)
	{
		const APlayerCameraManager* Camera = It->Get()->PlayerCameraManager;
		if (const AMonsterCharacter* Mine = Camera ? Cast<AMonsterCharacter>(Camera->GetViewTarget()) : nullptr)
		{
			const FVector Eye = Camera->GetCameraLocation();
			Looks.Add({ Eye / Kaiju::Metre, (Mine->GetActorLocation() - Eye).GetSafeNormal() });
		}
	}
	for (const FLook& Look : Looks)
	{
		ForNear(FVector2D(Look.Eye), BoardAhead + LensRoom, [&](int32 I)
		{
			FThing& Thing = Things[I];
			if (!Thing.bAway && IsInTheWay(Thing, Look, LensRoom))
			{
				Thing.bAway = true;
				Away.Add(I);
				Show(Thing);
			}
		});
	}
	for (int32 I = Away.Num() - 1; I >= 0; --I)
	{
		FThing& Thing = Things[Away[I]];
		if (!Looks.ContainsByPredicate([&](const FLook& Look) { return IsInTheWay(Thing, Look, LensLeaves); }))
		{
			Thing.bAway = false;
			Show(Thing);
			Away.RemoveAtSwap(I);
		}
	}
}

bool AStreetProps::IsInTheWay(const FThing& Thing, const FLook& Look, double Room) const
{
	const FStreetPropKind& Kind = Kinds[Thing.Kind];
	if (!Thing.bBoard && Kind.Height >= LeavesFrom)
	{
		return false;
	}
	const FVector Foot = Kind.Places[Thing.Index].GetTranslation() / Kaiju::Metre;
	FVector Here, There;
	FMath::SegmentDistToSegmentSafe(Foot, Foot + FVector(0.0, 0.0, Kind.Height), Look.Eye, Look.Eye + Look.Way * (Thing.bBoard ? BoardAhead : 0.0), Here, There);
	return FVector::DistSquared(Here, There) < Room * Room;
}

template <typename TDo>
void AStreetProps::ForHiding(const UWorld& World, const FVector& Eye, const FVector& Feet, double Wide, double Tall, TDo&& Do)
{
	/** Lamps and signs are too thin to hide anything. */
	constexpr double Bulky = 2.0;
	/** Leaves this near to the lens have dissolved. */
	constexpr double Gone = 15.0;
	const FVector2D From(Eye), Way = FVector2D(Feet) - From;
	const double Long = Way.Size();
	const FVector Across(-Way.Y / FMath::Max(1.0, Long), Way.X / FMath::Max(1.0, Long), 0.0);
	for (TActorIterator<AStreetProps> It(&World); It && Long > 1.0; ++It)
	{
		for (FThing& Thing : It->Things)
		{
			const FStreetPropKind& Kind = It->Kinds[Thing.Kind];
			if (!Thing.bStands || !Kind.Mesh)
			{
				continue;
			}
			const FTransform& Where = Kind.Places[Thing.Index];
			const FVector Half = Kind.Mesh->GetBounds().BoxExtent * Where.GetScale3D() / Kaiju::Metre;
			// A sign is wide from the front only.
			const double Radius = FMath::Abs(Where.GetUnitAxis(EAxis::X) | Across) * Half.X + FMath::Abs(Where.GetUnitAxis(EAxis::Y) | Across) * Half.Y;
			const FVector2D Off = Thing.Place - From;
			const double Ahead = (Off | Way) / Long;
			if (Radius < Bulky || Ahead < Gone || Ahead > Long)
			{
				continue;
			}
			// What is looked at fills a wedge that starts at the eye.
			const double Share = Ahead / Long;
			const double Aside = FMath::Abs(FVector2D::CrossProduct(Way, Off)) / Long;
			const double Top = Where.GetTranslation().Z / Kaiju::Metre + Half.Z * 2.0;
			const double Reaches = Eye.Z + (Top - Eye.Z) / Share - Feet.Z;
			if (Aside < Radius + Wide * 0.5 * Share && Reaches > 0.0)
			{
				Do(**It, Thing, FMath::Min(1.0, Radius * 2.0 / (Wide * Share)), FMath::Min(1.0, Reaches / Tall));
			}
		}
	}
}

double AStreetProps::Hides(const UWorld& World, const FVector& Eye, const FVector& Feet, double Wide, double Tall)
{
	double Side = 0.0, Up = 0.0;
	ForHiding(World, Eye, Feet, Wide, Tall, [&](AStreetProps&, FThing&, double Aside, double High)
	{
		// One tree behind another hides nothing more.
		Side += Aside;
		Up = FMath::Max(Up, High);
	});
	return FMath::Min(Side, 1.0) * Up;
}

void AStreetProps::ClearView(const UWorld& World, const FVector& Eye, const FVector& Feet, double Wide, double Tall)
{
	/** What only covers the feet stands there naturally. */
	constexpr double Low = 0.16;
	ForHiding(World, Eye, Feet, Wide, Tall, [&](AStreetProps& Street, FThing& Thing, double, double High)
	{
		if (High > Low)
		{
			Street.Hide(Thing);
		}
	});
}

void AStreetProps::ClearLens(const UWorld& World, const FVector& Eye, double Radius)
{
	/** A billboard is a wall from further away than a lamp is a line. */
	constexpr double BoardRoom = 2.6;
	for (TActorIterator<AStreetProps> It(&World); It; ++It)
	{
		It->ForNear(FVector2D(Eye), Radius * BoardRoom, [&](int32 I)
		{
			FThing& Thing = It->Things[I];
			const FStreetPropKind& Kind = It->Kinds[Thing.Kind];
			if (!Thing.bBoard && FVector2D::Distance(Thing.Place, FVector2D(Eye)) > Radius)
			{
				return;
			}
			const double Top = Kind.Places[Thing.Index].GetTranslation().Z / Kaiju::Metre + Kind.Height;
			// A bench far below the lens is out of the picture.
			if (Thing.bStands && (Thing.bBoard || Kind.Height < LeavesFrom) && Top > Eye.Z - Radius * 0.35)
			{
				It->Hide(Thing);
			}
		});
	}
}
