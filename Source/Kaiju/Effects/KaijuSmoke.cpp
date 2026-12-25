#include "Effects/KaijuSmoke.h"
#include "City/BuildingData.h"
#include "City/DestructibleBuilding.h"
#include "City/KaijuCitySubsystem.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Components/PointLightComponent.h"
#include "Effects/KaijuEffectsData.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "KaijuUnits.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Match/KaijuMatchSubsystem.h"

namespace
{
	/** Every one of them is up to 30 squares over one another, and a few that burn. */
	constexpr int32 MostColumns = 10;
	constexpr double PuffLife = 17.0;
	constexpr double PuffEvery = 0.25;
	/** Three out of four go early: higher up the rest have grown enough to close the gaps. */
	constexpr double Lives[] = { PuffLife, 3.0, 7.0, 3.0 };
	/** Seconds until a new fire smokes as much as it can */
	constexpr double Starts = 3.0;
	/** Metres across at the wall and at the end, of which the smoke itself fills a little more than half */
	constexpr double FirstSize = 10.0;
	constexpr double LastSize = 58.0;
	/** Hot smoke shoots up and cools down on the way. m/s and seconds. */
	constexpr double HotRise = 4.0;
	constexpr double CoolRise = 4.8;
	constexpr double Cools = 4.0;
	/** Seconds until the wind has it */
	constexpr double WindTakes = 2.2;
	/** Metres it stays off the wall while it climbs */
	constexpr double OffWall = 1.5;
	/** Metres to each side along the wall: a row of windows, not a pipe. In a hole it is a share of that, and it burns a little inside. */
	constexpr double FireWide = 4.5;
	constexpr double HoleWide = 0.42;
	constexpr double HoleDeep = 2.2;
	/** Metres from the blow up to the floor that burns, and how far up the building that may be: in metres at least, and as a share */
	constexpr double FloorUp = 9.0;
	constexpr double LowestFloor = 12.0;
	constexpr double HighestFloor = 0.72;
	/** Share of the way in one second that the wind needs to follow the storm, as slowly as the sky does */
	constexpr double WindChange = 0.25;
	/** Flames side by side, and how wide and how high the tallest of them is. The smoke leaves them this high up. Metres. */
	constexpr int32 FlamesEach = 5;
	constexpr double FlameWide = 5.5;
	constexpr double FlameHigh = 9.5;
	constexpr double SmokeFrom = 3.5;
	/** Metres that the tip of a flame leans for every metre that it is high and every m/s of wind */
	constexpr double FlameLeans = 0.055;
	/** Times a second it goes while its building is looked through, and comes back */
	constexpr double GoesIn = 3.0;
	/** Seconds until all of it has thinned out when the fire is out. Left alone, the last puffs would hang in the sky as balls. */
	constexpr double ThinsIn = 4.0;
	constexpr double FireLight = 3.0e4;

	double Rise(double Time) { return CoolRise * Time + HotRise * Cools * (1.0 - FMath::Exp(-Time / Cools)); }
	double Carried(double Time) { return Time - WindTakes * (1.0 - FMath::Exp(-Time / WindTakes)); }
}

bool UKaijuSmoke::DoesSupportWorldType(const EWorldType::Type WorldType) const
{
	return WorldType == EWorldType::Game || WorldType == EWorldType::PIE;
}

TStatId UKaijuSmoke::GetStatId() const
{
	RETURN_QUICK_DECLARE_CYCLE_STAT(UKaijuSmoke, STATGROUP_Tickables);
}

void UKaijuSmoke::OnWorldBeginPlay(UWorld& World)
{
	Super::OnWorldBeginPlay(World);
	Look = LoadObject<UKaijuEffectsData>(nullptr, TEXT("/Game/Effects/DA_Effects.DA_Effects"), nullptr, LOAD_NoWarn | LOAD_Quiet);
	FlameMaterial = LoadObject<UMaterialInterface>(nullptr, TEXT("/Game/Effects/M_Fire.M_Fire"), nullptr, LOAD_NoWarn | LOAD_Quiet);
	if (UKaijuCitySubsystem* City = World.GetSubsystem<UKaijuCitySubsystem>())
	{
		City->OnNews.AddUObject(this, &UKaijuSmoke::React);
	}
}

FVector2D UKaijuSmoke::WindIn(double Storm)
{
	// Off the harbour and up to the towers
	return FVector2D(0.55, -0.835) * FMath::Lerp(2.6, 9.5, Storm);
}

FVector UKaijuSmoke::Path(double Time, const FVector2D& Out, double Wall, const FVector2D& Wind)
{
	const double Up = Rise(Time), Into = Wind | Out;
	double Off = Into * Carried(Time);
	if (Into < 0.0)
	{
		// It can only follow the wind this way once it is over the roof.
		double Low = 0.0, High = PuffLife;
		for (int32 I = 0; I < 12; ++I)
		{
			const double Middle = (Low + High) * 0.5;
			(Rise(Middle) < Wall ? Low : High) = Middle;
		}
		Off = Into * Carried(FMath::Max(0.0, Time - High));
	}
	const FVector2D Side = (Wind - Out * Into) * Carried(Time) + Out * (Off + OffWall * (1.0 - FMath::Exp(-Time)));
	return FVector(Side, Up);
}

int32 UKaijuSmoke::CountPuffs() const
{
	int32 Sum = 0;
	for (const FColumn& One : Columns)
	{
		const double Last = FMath::Min(One.Age, One.OutAt);
		Sum += One.Seen > 0.0 ? FMath::Max(0, FMath::FloorToInt(Last / PuffEvery) - FMath::FloorToInt(FMath::Max(0.0, One.Age - PuffLife) / PuffEvery)) : 0;
	}
	return Sum;
}

void UKaijuSmoke::React(const FCityEvent& Event)
{
	if (Event.What == ECityNews::Struck)
	{
		Struck = Event.Building;
		StruckAt = Event.Place;
	}
	else if (Event.What == ECityNews::Damaged && Event.Building.IsValid())
	{
		// A crane or a shed is bare steel: it has no broken floors, and flames would hang in the air beside it.
		const UBuildingData& Kind = *Event.Building->Data;
		if (!Kind.Intact || Kind.Intact != Kind.Damaged)
		{
			Kindle(*Event.Building, Struck == Event.Building ? StruckAt : Event.Place - FVector(Event.Direction * 100.0, 0.0));
		}
	}
}

UKaijuSmoke::FHearth UKaijuSmoke::HearthOf(const UBuildingData& Kind, const FVector& Blow, double Above)
{
	const FBuildingHole* Hole = nullptr;
	for (const FBuildingHole& One : Kind.Holes)
	{
		Hole = !Hole || FVector::DistSquared(One.Middle, Blow) < FVector::DistSquared(Hole->Middle, Blow) ? &One : Hole;
	}
	const double Top = Kind.Height * HighestFloor;
	const FVector At = Hole ? Hole->Middle - FVector(0.0, 0.0, Hole->Reach.Z * 0.28) : FVector(FVector2D(Blow), FMath::Clamp(Blow.Z + Above, FMath::Min(LowestFloor, Top), Top));

	// Towers stand back from the street higher up.
	const FBuildingTier* Tier = Kind.Tiers.FindByPredicate([&](const FBuildingTier& One) { return At.Z >= One.Bottom && At.Z < One.Top; });
	const FVector2D Half = (Tier ? Tier->Size : Kind.Size) * 0.5, Center = Tier ? Tier->Center : FVector2D::ZeroVector, Local = FVector2D(At) - Center;
	const auto IsLong = [&](const FVector2D& Place) { return FMath::Abs(Place.X) / Half.X > FMath::Abs(Place.Y) / Half.Y; };
	// A hole at a corner is open to both sides, and burns towards the blow.
	const bool bCorner = Hole && Half.X - FMath::Abs(Local.X) < Hole->Reach.X * 0.6 && Half.Y - FMath::Abs(Local.Y) < Hole->Reach.Y * 0.6;
	const bool bLong = IsLong(bCorner ? FVector2D(Blow) - Center : Local);
	const FVector2D Faces(bLong ? FMath::Sign(Local.X) : 0.0, bLong ? 0.0 : FMath::Sign(Local.Y));
	const FVector2D Place(bLong ? Half.X * Faces.X : FMath::Clamp(Local.X, -Half.X * 0.7, Half.X * 0.7), bLong ? FMath::Clamp(Local.Y, -Half.Y * 0.7, Half.Y * 0.7) : Half.Y * Faces.Y);
	return { FVector(Center + Place, At.Z), Faces, Hole ? (bLong ? Hole->Reach.Y : Hole->Reach.X) * HoleWide : FireWide, Hole ? HoleDeep : 0.0 };
}

void UKaijuSmoke::Kindle(const ADestructibleBuilding& Building, const FVector& At)
{
	int32 Burning = 0;
	for (int32 I = Columns.Num() - 1; I >= 0; --I)
	{
		// The oldest goes out.
		Burning += Columns[I].OutAt > Columns[I].Age ? 1 : 0;
		Columns[I].OutAt = Burning >= MostColumns ? FMath::Min(Columns[I].OutAt, Columns[I].Age) : Columns[I].OutAt;
	}

	const FFootprint& Print = Building.GetFootprint();
	const FHearth Hearth = HearthOf(*Building.Data, FVector(Print.ToLocal(FVector2D(At)), At.Z - Building.GetGround()), FloorUp * Random.FRandRange(0.4f, 1.3f));
	FColumn& One = Columns.AddDefaulted_GetRef();
	One.Building = &Building;
	One.Out = Hearth.Out.GetRotated(Print.Yaw);
	One.Foot = FVector(Print.Center + FVector2D(Hearth.Foot).GetRotated(Print.Yaw), Building.GetGround() + Hearth.Foot.Z);
	One.Wide = Hearth.Wide;
	One.Deep = Hearth.Deep;
	One.Wall = Building.GetHeight() - Hearth.Foot.Z;
	const FVector Out(One.Out, 0.0);

	if (!Look || !Look->DustMesh || !Look->DustMaterial || IsRunningDedicatedServer())
	{
		return;
	}
	AActor* Actor = GetWorld()->SpawnActor<AActor>();
	UInstancedStaticMeshComponent* Puffs = NewObject<UInstancedStaticMeshComponent>(Actor);
	Actor->SetRootComponent(Puffs);
	Puffs->SetStaticMesh(Look->DustMesh);
	Puffs->SetMaterial(0, Look->DustMaterial);
	Puffs->NumCustomDataFloats = 5;
	Puffs->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	Puffs->SetCastShadow(false);
	// The material turns each square to the camera, which can take it outside its own bounds.
	Puffs->SetBoundsScale(2.f);
	Puffs->RegisterComponent();
	UPointLightComponent* Fire = NewObject<UPointLightComponent>(Actor);
	Fire->SetupAttachment(Puffs);
	Fire->SetCastShadows(false);
	Fire->SetAffectGlobalIllumination(false);
	Fire->SetAttenuationRadius(17.f * Kaiju::Metre);
	Fire->SetSourceRadius(1.5f * Kaiju::Metre);
	// Window panes would show the lamp and not the flames.
	Fire->SetSpecularScale(0.f);
	Fire->SetLightColor(FLinearColor(1.f, 0.33f, 0.07f));
	Fire->RegisterComponent();
	Fire->SetWorldLocation((One.Foot + Out * (3.5 - One.Deep) + FVector(0, 0, 1.0)) * Kaiju::Metre);
	One.Puffs = Puffs;
	One.Fire = Fire;
	Light(One, *Actor);
}

void UKaijuSmoke::Light(FColumn& One, AActor& Actor)
{
	if (!FlameMaterial)
	{
		return;
	}
	UInstancedStaticMeshComponent* Layer = NewObject<UInstancedStaticMeshComponent>(&Actor);
	Layer->SetupAttachment(Actor.GetRootComponent());
	Layer->SetStaticMesh(Look->DustMesh);
	Layer->CreateDynamicMaterialInstance(0, FlameMaterial);
	Layer->NumCustomDataFloats = 3;
	Layer->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	Layer->SetCastShadow(false);
	Layer->SetBoundsScale(2.f);
	// It shines in front of its own smoke, from wherever one looks at the two.
	Layer->SetTranslucencySortDistanceOffset(-50.f * Kaiju::Metre);
	Layer->RegisterComponent();
	One.Flames = Layer;
	const FVector Along(-One.Out.Y, One.Out.X, 0.0), Out(One.Out, 0.0);
	// In a small hole they are smaller, too.
	const double Large = FMath::Clamp(One.Wide / FireWide, 0.5, 1.2);
	for (int32 I = 0; I < FlamesEach; ++I)
	{
		// The middle one is the tallest, and every other one is nearer to the street.
		const double Beside = 2.0 * I / (FlamesEach - 1) - 1.0, Size = Large * (1.0 - 0.3 * FMath::Abs(Beside)) * Random.FRandRange(0.7f, 1.1f);
		const float Data[] = { Random.FRand(), (float)(FlameWide * Size), (float)(FlameHigh * Size) };
		const FVector Foot = One.Foot + Along * One.Wide * (Beside * 0.8 + Random.FRandRange(-0.12f, 0.12f)) + Out * ((I % 2 ? 1.8 : 1.0) - One.Deep) - FVector(0, 0, Random.FRandRange(0.f, 2.f));
		Layer->SetCustomData(Layer->AddInstance(FTransform(FQuat::Identity, Foot * Kaiju::Metre, FVector(FMath::Max(Data[1], Data[2]))), true), Data, false);
	}
}

void UKaijuSmoke::Draw(FColumn& One)
{
	UInstancedStaticMeshComponent* Layer = One.Puffs.Get();
	if (!Layer)
	{
		return;
	}
	const double Gone = FMath::Clamp((One.Age - One.OutAt) / ThinsIn, 0.0, 1.0);
	const double Seen = FMath::SmoothStep(0.0, 1.0, One.Seen), Burns = FMath::Clamp((One.OutAt - One.Age) * 2.0 + 1.0, 0.0, 1.0) * FMath::Min(1.0, One.Age);
	if (One.Fire.IsValid())
	{
		const double Flicker = 0.75 + 0.35 * FMath::PerlinNoise1D((float)(One.Age * 3.1 + One.Foot.X)) + 0.25 * FMath::PerlinNoise1D((float)(One.Age * 9.7));
		One.Fire->SetIntensity(FireLight * Flicker * Seen * Burns);
		One.Fire->SetVisibility(Seen * Burns > 0.0);
	}
	const FVector2D Wind = WindIn(Storm);
	if (UInstancedStaticMeshComponent* Flames = One.Flames.Get())
	{
		// Out of the wall and with the wind, but never into the wall
		UMaterialInstanceDynamic* Paint = CastChecked<UMaterialInstanceDynamic>(Flames->GetMaterial(0));
		Paint->SetVectorParameterValue(TEXT("Lean"), FVector((Wind - One.Out * FMath::Min(0.0, Wind | One.Out)) * FlameLeans + One.Out * 0.12, 0.0));
		Paint->SetScalarParameterValue(TEXT("Burns"), (float)(Seen * Burns));
		Flames->SetVisibility(Seen * Burns > 0.0);
	}
	Layer->SetVisibility(Seen > 0.0);
	if (Seen <= 0.0)
	{
		return;
	}

	// Where a puff is follows from when it left, so there is nothing to simulate. The oldest are drawn first.
	const FVector Along(-One.Out.Y, One.Out.X, 0.0), Out(One.Out, 0.0);
	const int32 First = FMath::FloorToInt(FMath::Max(0.0, One.Age - PuffLife) / PuffEvery) + 1, Last = FMath::FloorToInt(FMath::Min(One.Age, One.OutAt) / PuffEvery);
	TArray<FTransform> Places;
	TArray<TTuple<float, float, float, float, float>> Numbers;
	for (int32 I = First; I <= Last; ++I)
	{
		FRandomStream Luck(I * 7919 + (int32)One.Foot.X * 31);
		const double Time = One.Age - I * PuffEvery, Old = Time / PuffLife, Worn = FMath::Lerp(Time / Lives[I % 4], 1.0, Gone);
		if (Worn >= 1.0)
		{
			continue;
		}
		const double Size = FMath::Lerp(FirstSize, LastSize, FMath::Pow(Old, 0.8)) * Luck.FRandRange(0.85f, 1.15f);
		// Neighbours sway alike, so the column winds instead of shaking.
		const FVector Sway = FVector(FMath::Sin(I * 0.42), FMath::Cos(I * 0.31), 0.0) * (0.6 + 4.0 * Old);
		const FVector Start = Along * One.Wide * Luck.FRandRange(-1.f, 1.f) + FVector(0, 0, SmokeFrom + Luck.FRandRange(0.f, 2.4f));
		const FVector At = One.Foot + Start + Path(Time, One.Out, One.Wall, Wind) + Sway + Out * Size * 0.12;
		Places.Emplace(FQuat::Identity, At * Kaiju::Metre, FVector(Size));
		Numbers.Emplace((float)Worn, Luck.FRand(), (float)(Luck.FRandRange(1.3f, 1.6f) * Seen * FMath::Clamp(I * PuffEvery / Starts, 0.2, 1.0)), (float)Size, (float)FMath::Lerp(0.97, 0.78, Old));
	}
	// Those not needed are kept and shrunk to nothing: adding and removing them makes the engine set the layer up again.
	const int32 Shown = Places.Num();
	const FTransform Hidden(FQuat::Identity, One.Foot * Kaiju::Metre, FVector::ZeroVector);
	if (Layer->GetInstanceCount() == 0)
	{
		TArray<FTransform> All;
		All.Init(Hidden, FMath::CeilToInt(PuffLife / PuffEvery) + 1);
		Layer->AddInstances(All, false, true);
	}
	while (Places.Num() < Layer->GetInstanceCount())
	{
		Places.Add(Hidden);
	}
	Layer->BatchUpdateInstancesTransforms(0, Places, true, false, true);
	for (int32 I = 0; I < Shown; ++I)
	{
		const float Data[] = { Numbers[I].Get<0>(), Numbers[I].Get<1>(), Numbers[I].Get<2>(), Numbers[I].Get<3>(), Numbers[I].Get<4>() };
		Layer->SetCustomData(I, Data, false);
	}
}

void UKaijuSmoke::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	const UKaijuMatchSubsystem* Match = GetWorld()->GetSubsystem<UKaijuMatchSubsystem>();
	Storm += ((Match ? Match->GetStorm() : 0.0) - Storm) * (1.0 - FMath::Exp(-WindChange * DeltaTime));
	for (int32 I = Columns.Num() - 1; I >= 0; --I)
	{
		FColumn& One = Columns[I];
		One.Age += DeltaTime;
		const ADestructibleBuilding* Building = One.Building.Get();
		if (!Building || !Building->IsStanding())
		{
			One.OutAt = FMath::Min(One.OutAt, One.Age);
		}
		One.Seen = FMath::Clamp(One.Seen + (Building && Building->IsSeenThrough() ? -GoesIn : GoesIn) * DeltaTime, 0.0, 1.0);
		if (One.Age > One.OutAt + ThinsIn)
		{
			if (One.Puffs.IsValid())
			{
				One.Puffs->GetOwner()->Destroy();
			}
			Columns.RemoveAt(I);
			continue;
		}
		Draw(One);
	}
}
