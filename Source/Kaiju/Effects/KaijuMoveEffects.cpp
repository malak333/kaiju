#include "Effects/KaijuMoveEffects.h"
#include "Body/MonsterBodyComponent.h"
#include "City/KaijuCitySubsystem.h"
#include "City/RubblePile.h"
#include "Combat/KaijuCombatSubsystem.h"
#include "Components/PointLightComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Effects/KaijuEffects.h"
#include "Engine/SkeletalMesh.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "KaijuUnits.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterData.h"
#include "Monster/MonsterMovementComponent.h"
#include "Sound/SoundBase.h"

namespace
{
	/** Metres between two clouds of a trail */
	constexpr double TrailStep = 6.0;
	constexpr double ChargeEvery = 0.16;
	constexpr double RubbleEvery = 0.12;
	/** Enraged eyes burn less than unchained ones. */
	constexpr double RageHeat = 0.7;

	/** Rolling, dragging and running unchained */
	const FDustBurst TrailDust = FDustBurst::Make(4, 7.f, 3.2f, 6.f, 9.f, 5.f, 2.6f, 0.5f, 6, 0.8f, 16.f);
	/** Two feet or four pushing off */
	const FDustBurst PushDust = FDustBurst::Make(16, 5.f, 3.f, 6.f, 20.f, 3.f, 1.8f, 0.5f, 14, 0.6f, 18.f);
	/** Grit that jumps on the street around a held-back blow */
	const FDustBurst Tremble = FDustBurst::Make(3, 3.5f, 2.6f, 11.f, 5.f, 3.f, 1.2f, 0.35f, 7, 0.5f, 9.f);
	/** Pieces of a pile on their way to him */
	const FDustBurst Rubble = FDustBurst::Make(2, 5.f, 2.4f, 4.f, 2.f, 2.f, 1.4f, 0.4f, 12, 1.5f, 7.f);
	const FDustBurst RingDust = FDustBurst::Make(3, 9.f, 3.f, 4.f, 8.f, 9.f, 3.2f, 0.6f, 6, 1.2f, 26.f);

	/** Where the eyes are from the joint of the head with the body at rest, in metres and x forward, how big, and what colour they burn */
	struct FEyes
	{
		FVector Place;
		double Size;
		FLinearColor Colour;
	};
	FEyes EyesOf(const AMonsterCharacter& Monster, bool bUnchained)
	{
		return Monster.GetData()->Front > 0.f
			? FEyes{ FVector(5.45, 1.72, 0.9), 1.25, bUnchained ? FLinearColor(0.08f, 0.5f, 1.f) : FLinearColor(1.f, 0.12f, 0.02f) }
			: FEyes{ FVector(2.6, 2.3, 3.4), 1.5, FLinearColor(1.f, 0.2f, 0.02f) };
	}
}

bool UKaijuMoveEffects::DoesSupportWorldType(const EWorldType::Type WorldType) const
{
	return WorldType == EWorldType::Game || WorldType == EWorldType::PIE;
}

TStatId UKaijuMoveEffects::GetStatId() const
{
	RETURN_QUICK_DECLARE_CYCLE_STAT(UKaijuMoveEffects, STATGROUP_Tickables);
}

void UKaijuMoveEffects::OnWorldBeginPlay(UWorld& World)
{
	Super::OnWorldBeginPlay(World);
	Effects = World.GetSubsystem<UKaijuEffects>();
	// Whatever isn't there yet simply isn't heard.
	const auto Load = [](TArray<TObjectPtr<USoundBase>>& Into, std::initializer_list<const TCHAR*> Names)
	{
		for (const TCHAR* Name : Names)
		{
			if (USoundBase* Sound = LoadObject<USoundBase>(nullptr, *FString::Printf(TEXT("/Game/City/Sounds/%s.%s"), Name, Name), nullptr, LOAD_NoWarn | LOAD_Quiet))
			{
				Into.Add(Sound);
			}
		}
	};
	Load(GolemRoars, { TEXT("S_Golem_Roar_1"), TEXT("S_Golem_Roar_2") });
	Load(FenrirRoars, { TEXT("S_Fenrir_Roar_1"), TEXT("S_Fenrir_Roar_2") });
	Load(Rumbles, { TEXT("S_Debris_1"), TEXT("S_Debris_2"), TEXT("S_Debris_3") });
	if (UKaijuCombatSubsystem* Combat = World.GetSubsystem<UKaijuCombatSubsystem>())
	{
		Combat->OnMove.AddUObject(this, &UKaijuMoveEffects::React);
	}
}

void UKaijuMoveEffects::Roar(const AMonsterCharacter& Monster, double Volume)
{
	const FVector Head = Monster.GetActorLocation() / Kaiju::Metre + FVector(0, 0, Monster.GetData()->Height * 0.35);
	Effects->Play(Monster.GetData()->Front > 0.f ? FenrirRoars : GolemRoars, Head, Volume);
}

void UKaijuMoveEffects::Ring(const FVector& Middle, double Radius, int32 Clouds, double Strength)
{
	for (int32 I = 0; I < Clouds; ++I)
	{
		const FVector Way = FRotator(0.0, 360.0 * I / Clouds + Radius, 0.0).Vector();
		Effects->Burst(RingDust, Middle + Way * Radius, Strength, Way * 18.0);
	}
}

void UKaijuMoveEffects::React(const AMonsterCharacter& Monster, EMonsterMove Move, EMoveNews What)
{
	if (!Effects)
	{
		return;
	}
	const UMonsterMovementComponent& Movement = *Monster.GetMonsterMovement();
	const UMonsterData& Body = *Monster.GetData();
	const FVector Feet = Monster.GetFeet() / Kaiju::Metre;
	const FVector Velocity = Movement.Velocity / Kaiju::Metre;
	const EMoveKind Kind = Movement.GetFightStats().KindOf(Move);
	const auto Stamp = [&](double Strength, const FVector& Drift = FVector::ZeroVector)
	{
		Effects->Burst(PushDust, Feet, Strength, Drift);
		Effects->Play(Body.StepSounds, Feet, Strength * Body.StepVolume * 1.2);
		Effects->OnShake.Broadcast(Feet * Kaiju::Metre, 0.4 * Strength, 200.0);
	};

	if (What == EMoveNews::Begins)
	{
		if (Kind == EMoveKind::Landslide || Kind == EMoveKind::Unchained)
		{
			Roar(Monster, 1.7);
		}
		return;
	}
	if (What == EMoveNews::Grabs)
	{
		Effects->Play(Body.HeavySounds, Feet, 0.7);
		return;
	}
	if (What == EMoveNews::Throws && Kind == EMoveKind::Hurl)
	{
		Stamp(0.9);
		Effects->Play(Body.HeavySounds, Feet, 1.0);
		return;
	}
	if (What != EMoveNews::Goes)
	{
		return;
	}
	switch (Kind)
	{
	case EMoveKind::Brace:
		Stamp(0.8);
		break;
	case EMoveKind::Sidestep:
		Stamp(0.5, -Velocity * 0.15);
		Effects->Play(Body.LightSounds, Feet, 0.6);
		break;
	case EMoveKind::WallKick:
		Stamp(0.7, -Velocity * 0.2);
		Effects->Play(Body.LightSounds, Feet, 0.8);
		break;
	case EMoveKind::Pounce:
		Stamp(1.0, -Velocity * 0.2);
		Effects->Play(Body.HeavySounds, Feet, 1.0);
		break;
	case EMoveKind::Roll:
		Stamp(1.0);
		Effects->Play(Rumbles, Feet, 1.0);
		break;
	case EMoveKind::Landslide:
	{
		const double Reach = Movement.GetFightStats().Ultimate.Strike.Reach;
		for (int32 I = 1; I <= 3; ++I)
		{
			Ring(Feet, Reach * I / 3.0, 5 + I * 4, 1.0 - I * 0.15);
		}
		Effects->Play(Rumbles, Feet, 1.8);
		Effects->OnShake.Broadcast(Feet * Kaiju::Metre, 1.0, 600.0);
		break;
	}
	case EMoveKind::Unchained:
		Ring(Feet, 14.0, 10, 0.7);
		Effects->OnShake.Broadcast(Feet * Kaiju::Metre, 0.7, 300.0);
		break;
	default:
		break;
	}
}

UKaijuMoveEffects::FTrail& UKaijuMoveEffects::TrailOf(const AMonsterCharacter& Monster)
{
	if (FTrail* Known = Trails.FindByPredicate([&](const FTrail& One) { return One.Monster == &Monster; }))
	{
		return *Known;
	}
	FTrail& New = Trails.AddDefaulted_GetRef();
	New.Monster = &Monster;
	New.Last = Monster.GetFeet() / Kaiju::Metre;
	return New;
}

void UKaijuMoveEffects::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	if (!Effects)
	{
		return;
	}
	Time += DeltaTime;
	Trails.RemoveAll([](const FTrail& One) { return !One.Monster.IsValid(); });
	for (TActorIterator<AMonsterCharacter> It(GetWorld()); It; ++It)
	{
		// A hit pause stops this too.
		if (It->GetData() && It->GetMonsterMovement()->GetFight().Pause <= 0.0)
		{
			FTrail& Trail = TrailOf(**It);
			Follow(Trail, DeltaTime);
			Burn(Trail, DeltaTime);
		}
	}
}

void UKaijuMoveEffects::Follow(FTrail& Trail, double Dt)
{
	const AMonsterCharacter& Monster = *Trail.Monster;
	const UMonsterMovementComponent& Movement = *Monster.GetMonsterMovement();
	const FMonsterFight& Fight = Movement.GetFight();
	const FMonsterFightStats& Stats = Movement.GetFightStats();
	const FVector Feet = Monster.GetFeet() / Kaiju::Metre;
	const FVector Velocity = Movement.Velocity / Kaiju::Metre;

	const bool bRolls = Movement.IsRolling();
	const bool bPloughs = bRolls || (Movement.IsDragged() && Movement.IsMovingOnGround()) || (Movement.GetUnchained() > 0.0 && Movement.IsMovingOnGround());
	if (!bPloughs)
	{
		Trail.Last = Feet;
	}
	else if (FVector::Dist2D(Trail.Last, Feet) > TrailStep)
	{
		Trail.Last = Feet;
		const double Fast = FMath::Clamp(Velocity.Size2D() / 40.0, 0.4, 1.0);
		Effects->Burst(TrailDust, Feet, Fast * (bRolls ? 1.0 : 0.75), Velocity * 0.1);
		if (bRolls)
		{
			Effects->OnShake.Broadcast(Feet * Kaiju::Metre, 0.42 * Fast, 180.0);
			Effects->Play(Monster.GetData()->StepSounds, Feet, 0.75 * Fast);
		}
	}

	Trail.Next -= Dt;
	if (Trail.Next > 0.0)
	{
		return;
	}
	const FMonsterStrike* Strike = Fight.Strike(Stats);
	const bool bWindsUp = Strike && Fight.StrikeTime < Strike->WindUp;
	if (Strike && Fight.bHolding && Strike->ChargeBonus > 0.f)
	{
		const double Share = FMath::Clamp(Fight.HoldTime / Strike->Hold, 0.0, 1.0);
		Trail.Next = ChargeEvery;
		Effects->Burst(Tremble, Feet, 0.3 + 0.7 * Share);
		Effects->OnShake.Broadcast(Feet * Kaiju::Metre, 0.3 * Share, 150.0);
	}
	else if (bWindsUp && Fight.Doing(Stats, EMoveKind::Landslide))
	{
		Trail.Next = ChargeEvery;
		Effects->Burst(Tremble, Feet, 1.0);
		Effects->OnShake.Broadcast(Feet * Kaiju::Metre, 0.35 * Fight.StrikeTime / Strike->WindUp, 250.0);
	}
	else if (bWindsUp && Fight.Doing(Stats, EMoveKind::Rebuild))
	{
		Trail.Next = RubbleEvery;
		const UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>();
		if (const ARubblePile* Pile = City ? City->NearestPile(FVector2D(Feet), Stats.Signature.Within) : nullptr)
		{
			// Thrown so that it reaches his chest.
			const FVector At = Pile->GetActorLocation() / Kaiju::Metre;
			Effects->Burst(Rubble, At, 1.0, (Feet - At).GetSafeNormal2D() * FVector::Dist2D(Feet, At) * 0.8 + FVector(0, 0, 21.0));
		}
	}
}

void UKaijuMoveEffects::Burn(FTrail& Trail, double Dt)
{
	const AMonsterCharacter& Monster = *Trail.Monster;
	const UMonsterMovementComponent& Movement = *Monster.GetMonsterMovement();
	const EMonsterState State = Movement.GetFight().State;
	const bool bHowls = Movement.GetFight().Doing(Movement.GetFightStats(), EMoveKind::Unchained) != nullptr;
	const bool bUnchained = Movement.GetUnchained() > 0.0 || bHowls;
	const bool bRages = Monster.IsEnraged() && State != EMonsterState::Fallen;
	if (bRages && !Trail.bRoared && State != EMonsterState::GettingUp)
	{
		Trail.bRoared = true;
		Roar(Monster, 1.6);
		Effects->OnShake.Broadcast(Monster.GetFeet(), 0.6, 300.0);
	}
	const double Wanted = bUnchained ? 1.0 : bRages ? RageHeat : 0.0;
	Trail.Heat = FMath::Lerp(Wanted, Trail.Heat, FMath::Exp(-4.0 * Dt));
	if (Trail.Eyes.IsEmpty() && Wanted > 0.0 && !IsRunningDedicatedServer())
	{
		UMonsterBodyComponent* Body = Monster.FindComponentByClass<UMonsterBodyComponent>();
		UStaticMesh* Ball = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Sphere.Sphere"));
		UMaterialInterface* Material = LoadObject<UMaterialInterface>(nullptr, TEXT("/Game/Effects/M_Glow.M_Glow"), nullptr, LOAD_NoWarn | LOAD_Quiet);
		if (!Body || !Ball || !Material || Body->GetBoneIndex(TEXT("head")) == INDEX_NONE)
		{
			return;
		}
		AActor* Owner = Body->GetOwner();
		const FEyes Eyes = EyesOf(Monster, bUnchained);
		// The bone has axes of its own, so the place is turned into them with the pose the body was built in.
		FTransform AtRest = FTransform::Identity;
		const FReferenceSkeleton& Bones = Body->GetSkinnedAsset()->GetRefSkeleton();
		for (int32 Bone = Bones.FindBoneIndex(TEXT("head")); Bone != INDEX_NONE; Bone = Bones.GetParentIndex(Bone))
		{
			AtRest = AtRest * Bones.GetRefBonePose()[Bone];
		}
		const auto OnHead = [&AtRest](const FVector& Place) { return AtRest.InverseTransformVector(Place * Kaiju::Metre); };
		for (const double Side : { -1.0, 1.0 })
		{
			UStaticMeshComponent* Eye = NewObject<UStaticMeshComponent>(Owner);
			Eye->SetStaticMesh(Ball);
			Eye->SetCollisionEnabled(ECollisionEnabled::NoCollision);
			Eye->SetCastShadow(false);
			Eye->SetupAttachment(Body, TEXT("head"));
			Eye->RegisterComponent();
			Eye->SetRelativeLocation(OnHead(FVector(Eyes.Place.X, Eyes.Place.Y * Side, Eyes.Place.Z)));
			Trail.Glow = Trail.Glow.IsValid() ? Trail.Glow.Get() : UMaterialInstanceDynamic::Create(Material, Eye);
			Eye->SetMaterial(0, Trail.Glow.Get());
			Trail.Eyes.Add(Eye);
		}
		UPointLightComponent* Light = NewObject<UPointLightComponent>(Owner);
		Light->SetupAttachment(Body, TEXT("head"));
		Light->SetCastShadows(false);
		Light->SetAttenuationRadius(30.f * Kaiju::Metre);
		Light->RegisterComponent();
		Light->SetRelativeLocation(OnHead(FVector(Eyes.Place.X + 7.0, 0.0, Eyes.Place.Z - 1.0)));
		Trail.Light = Light;
	}
	const FEyes Eyes = EyesOf(Monster, bUnchained);
	const double Flicker = 0.85 + 0.15 * FMath::PerlinNoise1D((float)Time * 9.f);
	for (const TWeakObjectPtr<UStaticMeshComponent>& Eye : Trail.Eyes)
	{
		if (Eye.IsValid())
		{
			Eye->SetVisibility(Trail.Heat > 0.02);
			Eye->SetRelativeScale3D(FVector(Eyes.Size * FMath::Max(0.01, FMath::Sqrt(Trail.Heat))));
		}
	}
	if (Trail.Glow.IsValid() && Trail.Light.IsValid())
	{
		if (Wanted > 0.0)
		{
			Trail.Glow->SetVectorParameterValue(TEXT("Colour"), Eyes.Colour);
			Trail.Light->SetLightColor(Eyes.Colour);
		}
		Trail.Glow->SetScalarParameterValue(TEXT("Strength"), 16.0 * Trail.Heat * Flicker);
		Trail.Light->SetIntensity(1.0e6 * Trail.Heat * Flicker);
	}
}
