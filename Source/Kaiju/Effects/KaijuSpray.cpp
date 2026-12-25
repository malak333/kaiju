#include "Effects/KaijuSpray.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Effects/KaijuEffectsData.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "KaijuUnits.h"

namespace
{
	constexpr int32 MostSheets = 220;
	/** m/s2. Less than for a stone: most of it is air. */
	constexpr double Gravity = 18.0;
	/** What the pictures show, from make_spray.py: how high the plume gets in them, how fast it falls in them, and the share of a flight they cover. */
	constexpr double PicturedTop = 0.75;
	constexpr double PicturedGravity = 10.2;
	constexpr double PicturedTime = 0.73;
	/** Metres above the water, and a little more for every newer patch, so that they never fight over a pixel */
	constexpr double FoamLies = 0.10;
	/** Seconds a jet of dust can be seen, for each square root of a metre it reaches */
	constexpr double JetTime = 0.2;
}

bool UKaijuSpray::DoesSupportWorldType(const EWorldType::Type WorldType) const
{
	return WorldType == EWorldType::Game || WorldType == EWorldType::PIE;
}

TStatId UKaijuSpray::GetStatId() const
{
	RETURN_QUICK_DECLARE_CYCLE_STAT(UKaijuSpray, STATGROUP_Tickables);
}

void UKaijuSpray::OnWorldBeginPlay(UWorld& World)
{
	Super::OnWorldBeginPlay(World);
	Look = LoadObject<UKaijuEffectsData>(nullptr, TEXT("/Game/Effects/DA_Effects.DA_Effects"), nullptr, LOAD_NoWarn | LOAD_Quiet);
}

void UKaijuSpray::Rise(const FWaterBurst& Water, const FVector& At, double Large, double Strength, const FVector& Drift)
{
	const auto Add = [&](const FVector& Place, const FVector& Speed, double High)
	{
		FSheet& One = Sheets.AddDefaulted_GetRef();
		One.At = Place;
		One.Speed = Speed;
		One.High = High / PicturedTop;
		One.Wide = One.High * Random.FRandRange(0.95f, 1.35f);
		One.Age = 0.f;
		One.Life = PicturedTime * FMath::Sqrt(PicturedGravity * One.High / Gravity);
		One.Thickness = Random.FRandRange(0.75f, 1.f);
		One.Seed = Random.FRand();
		One.bFoam = false;
	};
	const double High = Water.Height * FMath::Sqrt(Large) * FMath::Lerp(0.45, 1.0, Strength);
	const int32 Count = FMath::CeilToInt(Water.Plumes * Large);
	for (int32 I = 0; I < Count; ++I)
	{
		const double Angle = (I + Random.FRand() * 0.7) / Count * UE_DOUBLE_TWO_PI;
		const FVector Out(FMath::Cos(Angle), FMath::Sin(Angle), 0.0);
		Add(At + Out * Water.Radius * Large * Random.FRandRange(0.7f, 1.15f), Out * Water.Speed * Large * Random.FRandRange(0.6f, 1.3f) + Drift, High * Random.FRandRange(0.6f, 1.05f));
	}
	Add(At, Drift, High * 1.25);

	FSheet& Foam = Sheets.AddDefaulted_GetRef();
	Foam.At = At + FVector(0, 0, FoamLies * Random.FRandRange(0.7f, 1.6f));
	Foam.Speed = Drift * 0.15;
	Foam.Wide = Water.Foam * Large * FMath::Lerp(0.6, 1.0, Strength);
	Foam.High = 0.f;
	Foam.Age = 0.f;
	Foam.Life = Water.FoamTime * Random.FRandRange(0.8f, 1.2f);
	Foam.Thickness = 0.85f;
	Foam.Seed = Random.FRand();
	Foam.bFoam = true;
	Sheets.RemoveAt(0, FMath::Max(0, Sheets.Num() - MostSheets));
}

void UKaijuSpray::Blast(const FVector& At, const FVector& Way, double Long, int32 Jets, const FVector& Drift)
{
	FVector Right, Up;
	Way.FindBestAxisVectors(Right, Up);
	const double Start = Random.FRand();
	for (int32 I = 0; I < Jets; ++I)
	{
		const double Angle = (I + Start + Random.FRandRange(-0.6f, 0.6f)) / Jets * UE_DOUBLE_TWO_PI;
		FSheet& One = Sheets.AddDefaulted_GetRef();
		One.Axis = (Right * FMath::Cos(Angle) + Up * FMath::Sin(Angle) - Way * Random.FRandRange(0.05f, 0.8f)).GetSafeNormal();
		One.High = Long * Random.FRandRange(0.4f, 1.25f) / PicturedTop;
		One.Wide = One.High * Random.FRandRange(0.55f, 1.1f);
		One.At = At;
		One.Speed = One.Axis * One.High * 0.35 + Drift;
		One.Age = 0.f;
		One.Life = JetTime * FMath::Sqrt(One.High) * Random.FRandRange(0.8f, 1.25f);
		One.Thickness = Random.FRandRange(0.6f, 0.95f);
		One.Seed = Random.FRand();
		One.bFoam = false;
		One.bStone = true;
	}
	Sheets.RemoveAt(0, FMath::Max(0, Sheets.Num() - MostSheets));
}

void UKaijuSpray::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	for (FSheet& One : Sheets)
	{
		One.Age += DeltaTime;
		One.At += One.Speed * DeltaTime;
	}
	Sheets.RemoveAll([](const FSheet& One) { return One.Age >= One.Life; });
	if (!Sheets.IsEmpty() || Shown > 0)
	{
		Draw();
	}
}

void UKaijuSpray::Draw()
{
	if (!Look || !Look->DustMesh || !Look->SprayMaterial || IsRunningDedicatedServer())
	{
		return;
	}
	if (!Layer)
	{
		AActor* Actor = GetWorld()->SpawnActor<AActor>();
		Layer = NewObject<UInstancedStaticMeshComponent>(Actor);
		Actor->SetRootComponent(Layer);
		Layer->SetStaticMesh(Look->DustMesh);
		Layer->SetMaterial(0, Look->SprayMaterial);
		Layer->NumCustomDataFloats = 9;
		Layer->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		Layer->SetGenerateOverlapEvents(false);
		Layer->SetCastShadow(false);
		// The material turns each square to the camera, which takes it outside its own bounds.
		Layer->SetBoundsScale(2.f);
		Layer->RegisterComponent();
	}
	TArray<FTransform> Places;
	for (const FSheet& One : Sheets)
	{
		Places.Emplace(FQuat::Identity, One.At * Kaiju::Metre, FVector(FMath::Max(One.Wide, One.High) * 1.5));
	}
	Shown = Places.Num();
	// Those not needed are kept and shrunk to nothing: adding and removing them makes the engine set the layer up again.
	const FTransform Hidden(FQuat::Identity, Shown > 0 ? Places[0].GetLocation() : FVector::ZeroVector, FVector::ZeroVector);
	if (Shown > Layer->GetInstanceCount())
	{
		TArray<FTransform> More;
		More.Init(Hidden, FMath::Max(64, Shown - Layer->GetInstanceCount()));
		Layer->AddInstances(More, false, true);
	}
	while (Places.Num() < Layer->GetInstanceCount())
	{
		Places.Add(Hidden);
	}
	Layer->BatchUpdateInstancesTransforms(0, Places, true, false, true);
	for (int32 I = 0; I < Shown; ++I)
	{
		const FSheet& One = Sheets[I];
		const float Numbers[] = { One.Age / One.Life, One.Seed, One.Thickness, One.Wide, One.High, One.bFoam ? 1.f : One.bStone ? -1.f : 0.f,
			(float)One.Axis.X, (float)One.Axis.Y, (float)One.Axis.Z };
		Layer->SetCustomData(I, Numbers, false);
	}
}
