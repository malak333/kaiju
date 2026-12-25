#include "Effects/KaijuEffects.h"
#include "AudioMixerBlueprintLibrary.h"
#include "City/CityData.h"
#include "City/KaijuCitySubsystem.h"
#include "Body/BodyMotion.h"
#include "Combat/KaijuCombatSubsystem.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Effects/KaijuEffectsData.h"
#include "Effects/KaijuSpray.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "Kaiju.h"
#include "KaijuUnits.h"
#include "Kismet/GameplayStatics.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterData.h"
#include "Monster/MonsterMovementComponent.h"
#include "Rules/LyingRules.h"
#include "Sound/SoundAttenuation.h"
#include "Sound/SoundBase.h"
#include "SubmixEffects/AudioMixerSubmixEffectDynamicsProcessor.h"
#include "SubmixEffects/AudioMixerSubmixEffectEQ.h"

namespace
{
	constexpr int32 MostPuffs = 900;
	constexpr int32 MostPieces = 500;
	/** Air stops dust quickly: share of its speed lost per second. */
	constexpr double DustDrag = 2.2;
	constexpr double PieceLife = 4.0;
	constexpr double PieceGravity = 24.5;
	constexpr double SlideStep = 5.0;
	/** Seconds between two splashes that are heard */
	constexpr double SplashEvery = 0.12;
	/** A body that tips over is down when nothing of its trunk is higher than this, in metres, or after this many seconds in any case. */
	constexpr double DownAt = 15.0;
	constexpr double LongestTip = 0.6;
	/** A cloud every so many metres along a body that comes down */
	constexpr double CloudEvery = 10.0;
	/** Jets of dust out of a light and a heavy blow, and how far they reach in metres: past the head or the fist that is in the way */
	constexpr int32 LightJets = 11;
	constexpr int32 HeavyJets = 15;
	constexpr double LightReach = 19.0;
	constexpr double HeavyReach = 27.0;
	/** From the spine of a monster to its skin, as a share of its radius. Whoever is long is slim. */
	constexpr double SkinAt = 1.15;
	constexpr double SlimSkinAt = 0.8;
}

FDustBurst FDustBurst::Make(int32 Puffs, float Size, float Growth, float Radius, float Speed, float Rise, float Life, float Thickness, int32 Pieces, float PieceSize, float PieceSpeed)
{
	FDustBurst Out;
	Out.Puffs = Puffs;
	Out.Size = Size;
	Out.Growth = Growth;
	Out.Radius = Radius;
	Out.Speed = Speed;
	Out.Rise = Rise;
	Out.Life = Life;
	Out.Thickness = Thickness;
	Out.Pieces = Pieces;
	Out.PieceSize = PieceSize;
	Out.PieceSpeed = PieceSpeed;
	return Out;
}

UKaijuEffectsData::UKaijuEffectsData()
{
	// Out of a blow it comes small, thick and fast.
	LightHit = FDustBurst::Make(12, 2.8f, 4.2f, 2.f, 25.f, 2.f, 1.1f, 0.4f, 24, 0.65f, 24.f);
	HeavyHit = FDustBurst::Make(18, 3.6f, 4.8f, 2.f, 36.f, 3.f, 1.5f, 0.45f, 44, 0.8f, 34.f);
	Wave = FDustBurst::Make(44, 9.f, 3.f, 12.f, 46.f, 3.f, 3.2f, 0.5f, 40, 0.8f, 26.f);
	Crash = FDustBurst::Make(30, 9.f, 3.f, 8.f, 24.f, 8.f, 3.5f, 0.65f, 50, 1.2f, 26.f);
	Down = FDustBurst::Make(24, 9.f, 3.4f, 9.f, 26.f, 8.f, 3.4f, 0.65f, 20, 0.9f, 24.f);
	Slide = FDustBurst::Make(3, 5.f, 3.f, 5.f, 6.f, 4.f, 2.2f, 0.45f, 3, 0.6f, 12.f);
}

bool UKaijuEffects::DoesSupportWorldType(const EWorldType::Type WorldType) const
{
	return WorldType == EWorldType::Game || WorldType == EWorldType::PIE;
}

TStatId UKaijuEffects::GetStatId() const
{
	RETURN_QUICK_DECLARE_CYCLE_STAT(UKaijuEffects, STATGROUP_Tickables);
}

void UKaijuEffects::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);
	Data = LoadObject<UKaijuEffectsData>(nullptr, TEXT("/Game/Effects/DA_Effects.DA_Effects"), nullptr, LOAD_NoWarn | LOAD_Quiet);
	if (!Data)
	{
		UE_LOG(LogKaiju, Display, TEXT("No effects data yet, so there is no dust or sound"));
		Data = NewObject<UKaijuEffectsData>(this);
	}
	Hearing = NewObject<USoundAttenuation>(this);
	FSoundAttenuationSettings& Ears = Hearing->Attenuation;
	Ears.DistanceAlgorithm = EAttenuationDistanceModel::NaturalSound;
	Ears.AttenuationShape = EAttenuationShape::Sphere;
	Ears.AttenuationShapeExtents = FVector(Data->Hearing.X * Kaiju::Metre);
	Ears.FalloffDistance = (Data->Hearing.Y - Data->Hearing.X) * Kaiju::Metre;
	Ears.bAttenuateWithLPF = true;
	Ears.LPFRadiusMin = 200.f * Kaiju::Metre;
	Ears.LPFRadiusMax = Data->Hearing.Y * Kaiju::Metre;
	// A 50 m body is not a point: nearby it is heard on both sides.
	Ears.NonSpatializedRadiusStart = 60.f * Kaiju::Metre;
	Ears.NonSpatializedRadiusEnd = 20.f * Kaiju::Metre;
}

void UKaijuEffects::Master()
{
	// Clearer on top, louder as a whole, and three towers coming down at once still don't crackle.
	USubmixEffectSubmixEQPreset* Tone = NewObject<USubmixEffectSubmixEQPreset>(this);
	FSubmixEffectSubmixEQSettings Bands;
	const auto Lift = [&Bands](float Frequency, float Octaves, float Decibels)
	{
		FSubmixEffectEQBand& Band = Bands.EQBands.AddDefaulted_GetRef();
		Band.Frequency = Frequency;
		Band.Bandwidth = Octaves;
		Band.GainDb = Decibels;
		Band.bEnabled = true;
	};
	Lift(260.f, 1.2f, -2.f);
	Lift(3200.f, 1.6f, 4.f);
	Lift(8500.f, 1.6f, 5.f);
	// SetSettings would only tell effects that already run.
	Tone->Settings = Bands;

	USubmixEffectDynamicsProcessorPreset* Limit = NewObject<USubmixEffectDynamicsProcessorPreset>(this);
	FSubmixEffectDynamicsProcessorSettings Loudness;
	Loudness.DynamicsProcessorType = ESubmixEffectDynamicsProcessorType::Limiter;
	Loudness.InputGainDb = 6.5f;
	Loudness.ThresholdDb = -9.f;
	Loudness.KneeBandwidthDb = 6.f;
	Loudness.LookAheadMsec = 5.f;
	Loudness.AttackTimeMsec = 1.f;
	Loudness.ReleaseTimeMsec = 180.f;
	Limit->Settings = Loudness;

	UAudioMixerBlueprintLibrary::ClearMasterSubmixEffects(this);
	UAudioMixerBlueprintLibrary::AddMasterSubmixEffect(this, Tone);
	UAudioMixerBlueprintLibrary::AddMasterSubmixEffect(this, Limit);
	Mastering = { Tone, Limit };
}

void UKaijuEffects::OnWorldBeginPlay(UWorld& World)
{
	Super::OnWorldBeginPlay(World);
	Master();
	if (UKaijuCombatSubsystem* Combat = World.GetSubsystem<UKaijuCombatSubsystem>())
	{
		Combat->OnHit.AddUObject(this, &UKaijuEffects::ReactToHit);
		Combat->OnWave.AddUObject(this, &UKaijuEffects::ReactToWave);
	}
}

void UKaijuEffects::ReactToBody(const AMonsterCharacter& Monster, const FBodyEvents& Events)
{
	const UMonsterData& Body = *Monster.GetData();
	const UMonsterMovementComponent& Movement = *Monster.GetMonsterMovement();
	const FVector Velocity = Movement.Velocity / Kaiju::Metre;
	const double Fast = FMath::Clamp(Velocity.Size2D() / Body.Body.FastSpeed, 0.0, 1.0);

	for (const FVector& Step : Events.Steps)
	{
		const double Strength = FMath::Lerp(0.45, 1.0, Fast);
		Burst(Body.StepDust, Step, Strength, Velocity * 0.15);
		OnStep.Broadcast(Monster, Step, Strength);
		Play(Body.StepSounds, Step, FMath::Lerp(0.6, 1.0, Fast) * Body.StepVolume);
		OnShake.Broadcast(Step * Kaiju::Metre, Body.StepShake * Strength, 160.0);
	}
	if (Events.bSwung)
	{
		const FVector At = Monster.GetActorLocation() / Kaiju::Metre;
		Play(Movement.GetFight().Attack == EStrikeClass::Light ? Body.LightSounds : Body.HeavySounds, At, 0.8, Events.SwungFrom);
	}

	const FVector Feet = Monster.GetFeet() / Kaiju::Metre;
	if (Events.bCameDown)
	{
		Tipping.Add(&Monster, 0.0);
	}
	if (Tipping.Contains(&Monster))
	{
		WaitForBody(Monster);
	}
	const bool bSliding = Movement.IsMovingOnGround() && Velocity.Size2D() > 8.0
		&& (Movement.GetFight().State == EMonsterState::Launched || Movement.GetFight().State == EMonsterState::Shoved || Movement.GetFight().State == EMonsterState::Staggered);
	FVector& Last = Slides.FindOrAdd(&Monster, Feet);
	if (!bSliding)
	{
		Last = Feet;
	}
	else if (FVector::Dist2D(Last, Feet) > SlideStep)
	{
		Last = Feet;
		Burst(Data->Slide, Feet, 1.0, Velocity * 0.4);
	}
}

void UKaijuEffects::WaitForBody(const AMonsterCharacter& Monster)
{
	const UMonsterMovementComponent& Movement = *Monster.GetMonsterMovement();
	const EMonsterState State = Movement.GetFight().State;
	const bool bTips = State == EMonsterState::Fallen || State == EMonsterState::Pinned;
	const FVector Feet = Monster.GetFeet() / Kaiju::Metre, Velocity = Movement.Velocity / Kaiju::Metre;
	const FLyingBody Lying = Monster.GetLying();
	double& Time = Tipping[&Monster];
	Time += GetWorld()->GetDeltaSeconds();
	if (!Movement.IsMovingOnGround() || (bTips && Time < LongestTip && FBox(Lying.Trunk).Max.Z - Feet.Z > DownAt))
	{
		return;
	}
	Tipping.Remove(&Monster);

	const double Hard = bTips ? 0.9 : FMath::Clamp(Velocity.Size() / 40.0, 0.4, 1.0);
	TArray<FVector> Clouds;
	for (const FVector& Place : Lying.Trunk)
	{
		if (!Clouds.ContainsByPredicate([&](const FVector& One) { return FVector::Dist2D(One, Place) < CloudEvery; }))
		{
			Clouds.Add(FVector(Place.X, Place.Y, Feet.Z));
			Burst(Data->Down, Clouds.Last(), Hard, Velocity * 0.3);
		}
	}
	Play(Data->DownSounds, Feet, Hard * 1.4);
	OnShake.Broadcast(Feet * Kaiju::Metre, 0.7 * Hard, 250.0);
	OnDown.Broadcast(Monster, Feet, Hard);
	Slides.Add(&Monster, Feet);
}

void UKaijuEffects::ReactToHit(const FKaijuHitEvent& Event)
{
	const AMonsterCharacter* Victim = Event.Victim.Get();
	if (!Victim)
	{
		return;
	}
	FVector At = Victim->GetActorLocation() / Kaiju::Metre;
	OnShake.Broadcast(At * Kaiju::Metre, Event.Outcome.Damage / 150.0, 600.0);
	if (Event.bCrushed)
	{
		// The building itself makes the dust and the noise.
		return;
	}
	if (Event.bCrash)
	{
		const double Hard = FMath::Clamp(Event.Outcome.Damage / 90.0, 0.4, 1.0);
		Burst(Data->Crash, At, Hard);
		Play(Data->CrashSounds, At, Hard * 1.6);
		return;
	}
	const bool bHeavy = Event.Outcome.Reaction == EHitReaction::Launch || Event.Outcome.Damage >= 100.0;
	const double Hard = FMath::Clamp(Event.Outcome.Damage / (bHeavy ? 140.0 : 45.0), 0.6, 1.0);
	FVector Way = FVector::ZeroVector;
	if (const AMonsterCharacter* Attacker = Event.Attacker.Get())
	{
		// Landslide throws up the ground someone stands on. Everything else has a fist, a jaw or a shoulder.
		const bool bFromBelow = Event.Move == EMonsterMove::Ultimate;
		const FVector From = Attacker->GetActorLocation() / Kaiju::Metre;
		Way = bFromBelow ? FVector::DownVector : FVector(KaijuRules::WayOf(FVector2D(At - From)), 0.0);
		FLyingBody Striking = Attacker->GetLying();
		if (const TOptional<FVector> Muzzle = Attacker->GetMuzzle())
		{
			Striking.Trunk.Add(*Muzzle);
		}
		At = bFromBelow ? Victim->GetFeet() / Kaiju::Metre : KaijuRules::LandsAt(Striking, Victim->GetLying(), Victim->GetData()->Radius * (Victim->GetData()->Front > 0.f ? SlimSkinAt : SkinAt));
		// Letting go of someone is no blow.
		const bool bThrown = Event.Move == EMonsterMove::Grab && Event.Outcome.Reaction == EHitReaction::Launch;
		if (UKaijuSpray* Spray = bThrown ? nullptr : GetWorld()->GetSubsystem<UKaijuSpray>())
		{
			Spray->Blast(At, Way, (bHeavy ? HeavyReach : LightReach) * FMath::Sqrt(Hard), bHeavy ? HeavyJets : LightJets, Event.Outcome.Velocity * 0.15);
		}
	}
	Burst(bHeavy ? Data->HeavyHit : Data->LightHit, At, Hard, Event.Outcome.Velocity * 0.2, Way);
	Play(bHeavy ? Data->HeavyHitSounds : Data->LightHitSounds, At, Hard * (bHeavy ? 1.7 : 1.1));
}

void UKaijuEffects::ReactToWave(const FVector& Origin, double Radius)
{
	const double Size = FMath::Clamp(Radius / 100.0, 0.3, 1.0);
	Burst(Data->Wave, Origin / Kaiju::Metre, Size);
	Play(Data->WaveSounds, Origin / Kaiju::Metre, Size * 1.3);
	OnShake.Broadcast(Origin, 0.6 * Size, Radius * 2.0);
}

void UKaijuEffects::Splash(const FVector& At, double Large, double Strength, const FVector& Drift)
{
	const UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>();
	UKaijuSpray* Spray = GetWorld()->GetSubsystem<UKaijuSpray>();
	if (!City || !Spray)
	{
		return;
	}
	const UCityData& Harbour = City->GetData();
	const FWaterBurst& Water = Harbour.Splash;
	const FVector Surface(At.X, At.Y, Harbour.WaterLevel);
	Spray->Rise(Water, Surface, Large, Strength, FVector(Drift.X, Drift.Y, 0.0));
	for (int32 I = FMath::CeilToInt(Water.Drops * Large * Strength); I > 0; --I)
	{
		const double Angle = Random.FRand() * UE_DOUBLE_TWO_PI;
		const FVector Out(FMath::Cos(Angle), FMath::Sin(Angle), 0.0);
		// As fast as it takes to get as high as the plumes, or a little higher.
		const double Up = FMath::Sqrt(2.0 * PieceGravity * Water.Height * Large) * Random.FRandRange(0.5f, 1.15f) * FMath::Lerp(0.7, 1.0, Strength);
		FPiece& Piece = Pieces.AddDefaulted_GetRef();
		Piece.Size = Water.DropSize * FMath::Lerp(0.3f, 1.2f, FMath::Cube(Random.FRand()));
		Piece.At = Surface + Out * Water.Radius * Large * Random.FRand();
		Piece.Speed = Out * Up * Random.FRandRange(0.1f, 0.5f) + FVector(0, 0, Up) + FVector(Drift.X, Drift.Y, 0.0);
		Piece.Axis = Random.VRand();
		Piece.Spin = 0.f;
		Piece.Turned = 0.f;
		Piece.Age = 0.f;
		Piece.Ground = Harbour.WaterLevel;
		Piece.bWater = true;
	}
	if (GetWorld()->GetTimeSeconds() > LastSplash + SplashEvery)
	{
		LastSplash = GetWorld()->GetTimeSeconds();
		Play(Harbour.SplashSounds.Sounds, Surface, FMath::Clamp(Large * Strength, 0.3, 1.5));
	}
}

void UKaijuEffects::Burst(const FDustBurst& Dust, const FVector& At, double Strength, const FVector& Drift, const FVector& Way)
{
	const UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>();
	if (City && At.Z < City->GetData().WaterLevel - 0.5)
	{
		// Twelve puffs of five metres are a foot.
		Splash(At, FMath::Clamp(FMath::Sqrt(Dust.Puffs * Dust.Size / 60.0), 0.5, 2.0), Strength, Drift * 0.6);
		return;
	}
	FVector Right, Ahead;
	(Way.IsZero() ? FVector::UpVector : Way).FindBestAxisVectors(Right, Ahead);
	const auto Around = [&](double Angle, double Back) { return Right * FMath::Cos(Angle) + Ahead * FMath::Sin(Angle) - Way * Back; };
	const bool bBlow = !Way.IsZero();
	const int32 Count = FMath::CeilToInt(Dust.Puffs * Strength);
	for (int32 I = 0; I < Count; ++I)
	{
		const FVector Out = Around((I + Random.FRand() * 0.8) / Count * UE_DOUBLE_TWO_PI, Random.FRandRange(0.f, 0.6f));
		FPuff& Puff = Puffs.AddDefaulted_GetRef();
		Puff.Size = Dust.Size * Random.FRandRange(0.7f, 1.2f) * FMath::Lerp(0.7, 1.0, Strength);
		Puff.At = At + Out * Dust.Radius * Random.FRandRange(bBlow ? 0.f : 0.6f, 1.1f) + FVector(0, 0, Puff.Size * 0.25);
		// On the street it runs outwards as a ring. A blow leaves some of it hanging where it landed.
		Puff.Speed = Out * Dust.Speed * (bBlow && I % 3 == 0 ? 0.08f : Random.FRandRange(0.5f, 1.2f)) * Strength + FVector(0, 0, Dust.Rise * Random.FRandRange(0.4f, 1.3f)) + Drift;
		Puff.Growth = Dust.Growth * Random.FRandRange(0.8f, 1.2f);
		Puff.Age = 0.f;
		Puff.Life = Dust.Life * Random.FRandRange(0.7f, 1.2f);
		Puff.Thickness = Dust.Thickness * Random.FRandRange(0.7f, 1.f) * FMath::Lerp(0.6, 1.0, Strength);
		Puff.Seed = Random.FRand();
		Puff.Shade = Dust.Shade;
	}
	const int32 Grit = FMath::CeilToInt(Dust.Pieces * Strength);
	double Street = At.Z;
	FHitResult Hit;
	const FVector Top = At * Kaiju::Metre + FVector(0, 0, Kaiju::Metre);
	if (Grit > 0 && GetWorld()->LineTraceSingleByObjectType(Hit, Top, Top - FVector(0, 0, 80.0 * Kaiju::Metre), FCollisionObjectQueryParams(ECC_WorldStatic)))
	{
		Street = Hit.ImpactPoint.Z / Kaiju::Metre;
	}
	for (int32 I = 0; I < Grit; ++I)
	{
		const FVector Out = Around(Random.FRand() * UE_DOUBLE_TWO_PI, Random.FRandRange(0.f, 0.9f));
		FPiece& Piece = Pieces.AddDefaulted_GetRef();
		// Many small ones, few big ones.
		Piece.Size = Dust.PieceSize * FMath::Lerp(0.35f, 1.5f, FMath::Cube(Random.FRand()));
		Piece.At = At + Out * Dust.Radius * Random.FRand();
		Piece.Speed = (Out * Random.FRandRange(0.2f, 0.7f) + FVector(0, 0, Random.FRandRange(0.4f, 1.f))) * Dust.PieceSpeed * Strength + Drift;
		Piece.Axis = Random.VRand();
		Piece.Spin = Random.FRandRange(3.f, 14.f);
		Piece.Turned = 0.f;
		Piece.Age = 0.f;
		Piece.Ground = Street;
		Piece.bWater = false;
	}
	// The oldest go first.
	Puffs.RemoveAt(0, FMath::Max(0, Puffs.Num() - MostPuffs));
	Pieces.RemoveAt(0, FMath::Max(0, Pieces.Num() - MostPieces));
}

USoundBase* UKaijuEffects::Pick(const TArray<TObjectPtr<USoundBase>>& Sounds)
{
	if (Sounds.IsEmpty())
	{
		return nullptr;
	}
	int32& Last = LastPlayed.FindOrAdd(&Sounds, INDEX_NONE);
	int32 Next = Random.RandHelper(Sounds.Num());
	Next = Next == Last ? (Next + 1) % Sounds.Num() : Next;
	Last = Next;
	return Sounds[Next];
}

void UKaijuEffects::Play(const TArray<TObjectPtr<USoundBase>>& Sounds, const FVector& At, double Volume, double From)
{
	if (USoundBase* Sound = Pick(Sounds))
	{
		UGameplayStatics::PlaySoundAtLocation(this, Sound, At * Kaiju::Metre, FRotator::ZeroRotator, Volume * Random.FRandRange(0.88f, 1.f),
			Random.FRandRange(0.94f, 1.05f), From, Hearing);
	}
}

UAudioComponent* UKaijuEffects::Start(const TArray<TObjectPtr<USoundBase>>& Sounds, const FVector& At, double Volume)
{
	USoundBase* Sound = Pick(Sounds);
	return Sound ? UGameplayStatics::SpawnSoundAtLocation(this, Sound, At * Kaiju::Metre, FRotator::ZeroRotator, Volume, Random.FRandRange(0.94f, 1.05f), 0.f, Hearing) : nullptr;
}

void UKaijuEffects::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	const double Drag = FMath::Exp(-DustDrag * DeltaTime);
	for (FPuff& Puff : Puffs)
	{
		Puff.Age += DeltaTime;
		Puff.Speed *= Drag;
		Puff.At += Puff.Speed * DeltaTime;
	}
	Puffs.RemoveAll([](const FPuff& Puff) { return Puff.Age >= Puff.Life; });
	for (FPiece& Piece : Pieces)
	{
		Piece.Age += DeltaTime;
		Piece.Turned += Piece.Spin * DeltaTime;
		Piece.Speed.Z -= PieceGravity * DeltaTime;
		Piece.At += Piece.Speed * DeltaTime;
		const double Low = Piece.Ground + Piece.Size * 0.3;
		if (Piece.At.Z < Low && Piece.Speed.Z < 0.0)
		{
			if (Piece.bWater)
			{
				Piece.Age = PieceLife;
				continue;
			}
			Piece.At.Z = Low;
			Piece.Speed = Piece.Speed.Z < -4.0 ? FVector(Piece.Speed.X * 0.5, Piece.Speed.Y * 0.5, -Piece.Speed.Z * 0.3) : FVector::ZeroVector;
			Piece.Spin *= Piece.Speed.IsZero() ? 0.f : 0.5f;
		}
	}
	Pieces.RemoveAll([](const FPiece& Piece) { return Piece.Age >= PieceLife; });
	Draw();
}

UInstancedStaticMeshComponent* UKaijuEffects::MakeLayer(AActor& Actor, UStaticMesh* Mesh, UMaterialInterface* Material, int32 Numbers)
{
	UInstancedStaticMeshComponent* Layer = NewObject<UInstancedStaticMeshComponent>(&Actor);
	Layer->SetStaticMesh(Mesh);
	if (Material)
	{
		Layer->SetMaterial(0, Material);
	}
	Layer->NumCustomDataFloats = Numbers;
	Layer->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	Layer->SetGenerateOverlapEvents(false);
	Layer->SetupAttachment(Actor.GetRootComponent());
	Layer->RegisterComponent();
	return Layer;
}

void UKaijuEffects::Draw()
{
	if (!Data->DustMesh || !Data->DustMaterial || !Data->GritMesh || IsRunningDedicatedServer())
	{
		return;
	}
	if (!PuffLayer)
	{
		AActor* Actor = GetWorld()->SpawnActor<AActor>();
		USceneComponent* Middle = NewObject<USceneComponent>(Actor);
		Actor->SetRootComponent(Middle);
		Middle->RegisterComponent();
		PuffLayer = MakeLayer(*Actor, Data->DustMesh, Data->DustMaterial, 5);
		PuffLayer->SetCastShadow(false);
		// The material turns each square to the camera, which can take it outside its own bounds.
		PuffLayer->SetBoundsScale(2.f);
		PieceLayer = MakeLayer(*Actor, Data->GritMesh, Data->GritMaterial, 1);
	}

	// Instances are kept and shrunk to nothing when not needed: adding and removing them makes the engine set the layer up again.
	const auto Fit = [](UInstancedStaticMeshComponent& Layer, int32& Shown, TArray<FTransform>& Places)
	{
		const int32 Wanted = Places.Num();
		if (Wanted == 0 && Shown == 0)
		{
			return;
		}
		const FTransform Hidden(FQuat::Identity, Wanted > 0 ? Places[0].GetLocation() : FVector::ZeroVector, FVector::ZeroVector);
		if (Wanted > Layer.GetInstanceCount())
		{
			TArray<FTransform> More;
			More.Init(Hidden, FMath::Max(64, Wanted - Layer.GetInstanceCount()));
			Layer.AddInstances(More, false, true);
		}
		while (Places.Num() < Layer.GetInstanceCount())
		{
			Places.Add(Hidden);
		}
		Layer.BatchUpdateInstancesTransforms(0, Places, true, false, true);
		Shown = Wanted;
	};

	TArray<FTransform> Places;
	Places.Reserve(FMath::Max(Puffs.Num(), Pieces.Num()));
	for (const FPuff& Puff : Puffs)
	{
		const double Age = Puff.Age / Puff.Life;
		const double Size = Puff.Size * FMath::Lerp(1.0, (double)Puff.Growth, 1.0 - FMath::Square(1.0 - Age));
		Places.Emplace(FQuat::Identity, Puff.At * Kaiju::Metre, FVector(Size));
	}
	Fit(*PuffLayer, ShownPuffs, Places);
	for (int32 I = 0; I < Puffs.Num(); ++I)
	{
		const FPuff& Puff = Puffs[I];
		const float Numbers[] = { Puff.Age / Puff.Life, Puff.Seed, Puff.Thickness, (float)Places[I].GetScale3D().X, Puff.Shade };
		PuffLayer->SetCustomData(I, Numbers, false);
	}

	Places.Reset();
	for (const FPiece& Piece : Pieces)
	{
		// It sinks away at the end instead of blinking out.
		const double Left = FMath::Clamp((PieceLife - Piece.Age) / 0.5, 0.0, 1.0);
		Places.Emplace(FQuat(Piece.Axis, Piece.Turned), Piece.At * Kaiju::Metre, FVector(Piece.Size * FMath::Max(Left, 0.01)));
	}
	Fit(*PieceLayer, ShownPieces, Places);
	for (int32 I = 0; I < Pieces.Num(); ++I)
	{
		const float Water = Pieces[I].bWater ? 1.f : 0.f;
		PieceLayer->SetCustomData(I, MakeArrayView(&Water, 1), false);
	}
}
