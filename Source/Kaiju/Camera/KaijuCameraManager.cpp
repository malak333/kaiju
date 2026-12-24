#include "Camera/KaijuCameraManager.h"
#include "Effects/KaijuEffects.h"
#include "Engine/GameViewportClient.h"
#include "Engine/LocalPlayer.h"
#include "Engine/World.h"
#include "GameFramework/PlayerController.h"
#include "KaijuUnits.h"
#include "Match/KaijuMatchSubsystem.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterData.h"

namespace
{
	/** Share of a frame the shutter is open, and percent of the screen a blur may be long */
	constexpr float Blur = 0.25f;
	constexpr float MostBlur = 2.f;
	/** Metres. Soft keeps the camera comfortably off the street, hard is never broken. */
	constexpr double SoftClearance = 4.0;
	constexpr double HardClearance = 1.5;
	constexpr double LiftRate = 12.0;
	constexpr double DropRate = 3.0;
	/** A jump further than this in one frame is a respawn, not movement. */
	constexpr double SnapDistance = 100.0;
	/** The strongest shake: degrees, and metres. */
	constexpr double ShakeTurn = 1.6;
	constexpr double ShakeMove = 1.5;
	constexpr double ShakeFade = 1.8;
	/** m/s down for the strongest jolt, and degrees for each metre. */
	constexpr double JoltSpeed = 14.0;
	constexpr double JoltTurn = 0.8;
}

void AKaijuCameraManager::BeginPlay()
{
	Super::BeginPlay();
	if (UKaijuEffects* Effects = GetWorld()->GetSubsystem<UKaijuEffects>())
	{
		Effects->OnShake.AddWeakLambda(this, [this](const FVector& Origin, double Strength, double Reach)
		{
			Shake(Strength * FMath::Clamp(1.5 - FVector::Dist(Origin, GetCameraLocation()) / (Reach * Kaiju::Metre), 0.0, 1.0));
		});
	}
}

void AKaijuCameraManager::Shake(double Strength)
{
	Strength = FMath::Clamp(Strength, 0.0, 1.0) * ShakeShare;
	Shaking = FMath::Max(Shaking, Strength);
	Jolt.Speed = FMath::Min(Jolt.Speed, -JoltSpeed * Strength);
}

void AKaijuCameraManager::EndPlay(const EEndPlayReason::Type Reason)
{
	Fade.Clear();
	Super::EndPlay(Reason);
}

void AKaijuCameraManager::UpdateViewTargetInternal(FTViewTarget& OutVT, float DeltaTime)
{
	// Before and after a fight everyone sees the same scene.
	const UKaijuMatchSubsystem* Match = GetWorld()->GetSubsystem<UKaijuMatchSubsystem>();
	double Black = 0.0;
	if (Match && Match->GetShots().Look(OutVT.POV, Black))
	{
		if (Following.IsValid() || Scene != Match->GetShots().GetView())
		{
			Fade.Clear();
			Following = nullptr;
			Scene = Match->GetShots().GetView();
			SetGameCameraCutThisFrame();
		}
		return;
	}
	const AMonsterCharacter* Monster = Cast<AMonsterCharacter>(OutVT.Target);
	if (!Monster || !Monster->GetData() || !PCOwner)
	{
		Super::UpdateViewTargetInternal(OutVT, DeltaTime);
		return;
	}

	const FMonsterCameraStats& Stats = Monster->GetData()->Camera;
	const FVector Feet = Monster->GetFeet();
	if (Following != Monster || FVector::Dist(Feet, LastFeet) > SnapDistance * Kaiju::Metre)
	{
		Fade.Clear();
		Following = Monster;
		Pivot = LastFeet = Feet;
		Lift = 0.0;
		Fov = Stats.FieldOfView;
		ViewPitchMin = Stats.PitchMin;
		ViewPitchMax = Stats.PitchMax;
		SetGameCameraCutThisFrame();
	}

	for (int32 Axis = 0; Axis < 3; ++Axis)
	{
		Pivot[Axis] = KaijuCamera::Follow(Pivot[Axis], LastFeet[Axis], Feet[Axis], Axis == 2 ? Stats.LagRateUp : Stats.LagRate, DeltaTime);
	}
	Pivot = Feet + (Pivot - Feet).GetClampedToMaxSize(Stats.LagMax * Kaiju::Metre);
	LastFeet = Feet;

	const double WantedFov = KaijuCamera::WantedFieldOfView(Stats, Monster->GetVelocity().Size2D() / Kaiju::Metre);
	Fov = FMath::Lerp(WantedFov, Fov, FMath::Exp(-Stats.WidenRate * DeltaTime));

	FRotator Control = PCOwner->GetControlRotation();
	Control.Yaw += TestYaw;
	const double Pitch = FMath::Clamp<double>(FRotator::NormalizeAxis(Control.Pitch), Stats.PitchMin, Stats.PitchMax);
	FVector Camera = Pivot + KaijuCamera::Offset(Stats, Control.Yaw, Pitch, Fov) * TestDistance * KaijuCamera::FitDistance(Aspect()) * Kaiju::Metre;

	const double Ground = GroundBelow(*Monster, Camera);
	const double WantedLift = FMath::Max(0.0, Ground + SoftClearance * Kaiju::Metre - Camera.Z);
	Lift = FMath::Lerp(WantedLift, Lift, FMath::Exp(-(WantedLift > Lift ? LiftRate : DropRate) * DeltaTime));
	Camera.Z = FMath::Max(Camera.Z + Lift, Ground + HardClearance * Kaiju::Metre);

	Shaking = FMath::Max(0.0, Shaking - ShakeFade * DeltaTime);
	ShakeTime += DeltaTime;
	const double Now = Shaking * Shaking;
	const auto Noise = [this](double Row) { return (double)FMath::PerlinNoise1D((float)(ShakeTime * 14.0 + Row * 37.0)); };
	Camera += FVector(Noise(1), Noise(2), FMath::Abs(Noise(3))) * Now * ShakeMove * Kaiju::Metre;

	// The street drops under every step and every blow, and comes back up once.
	Jolt.Step(0.0, 2.6, 0.5, DeltaTime);
	Camera.Z += FMath::Max(Jolt.At * Kaiju::Metre, Ground + HardClearance * Kaiju::Metre - Camera.Z);

	Fade.Update(*Monster, Camera, DeltaTime);

	OutVT.POV.Location = Camera;
	OutVT.POV.Rotation = FRotator(Pitch + Noise(4) * Now * ShakeTurn + Jolt.At * JoltTurn, Control.Yaw + Noise(5) * Now * ShakeTurn, Noise(6) * Now * ShakeTurn);
	OutVT.POV.FOV = KaijuCamera::FitFieldOfView(Fov, Aspect());
	// The field of view above is meant for 16:9. The engine assumes 4:3 unless told.
	OutVT.POV.AspectRatio = 16.f / 9.f;
	OutVT.POV.PerspectiveNearClipPlane = 50.f;
	// Streets rush past close to the camera, and at the engine's strength that hides the fight.
	OutVT.POV.PostProcessBlendWeight = 1.f;
	OutVT.POV.PostProcessSettings.bOverride_MotionBlurAmount = true;
	OutVT.POV.PostProcessSettings.MotionBlurAmount = Blur;
	OutVT.POV.PostProcessSettings.bOverride_MotionBlurMax = true;
	OutVT.POV.PostProcessSettings.MotionBlurMax = MostBlur;
}

double AKaijuCameraManager::Aspect() const
{
	const ULocalPlayer* Player = PCOwner ? PCOwner->GetLocalPlayer() : nullptr;
	FVector2D Screen(16.0, 9.0);
	if (Player && Player->ViewportClient)
	{
		Player->ViewportClient->GetViewportSize(Screen);
	}
	const FVector2D Part = Player ? Screen * Player->Size : Screen;
	return Part.X > 1.0 && Part.Y > 1.0 ? Part.X / Part.Y : 16.0 / 9.0;
}

double AKaijuCameraManager::GroundBelow(const AMonsterCharacter& Monster, const FVector& Camera) const
{
	const double FeetZ = Monster.GetFeet().Z;
	const FVector From(Camera.X, Camera.Y, FeetZ + Monster.GetData()->Height * 0.6 * Kaiju::Metre);
	const FVector To(Camera.X, Camera.Y, FeetZ - 100.0 * Kaiju::Metre);

	// Buildings have their own type, so a roof never counts as ground.
	FCollisionObjectQueryParams Types(ECC_WorldStatic);
	Types.AddObjectTypesToQuery(ECC_Rubble);
	FHitResult Hit;
	const FCollisionQueryParams Params(SCENE_QUERY_STAT(KaijuCameraGround), false, &Monster);
	const bool bFound = GetWorld()->SweepSingleByObjectType(Hit, From, To, FQuat::Identity, Types, FCollisionShape::MakeSphere(100.f), Params);
	return bFound && !Hit.bStartPenetrating ? Hit.ImpactPoint.Z : FeetZ;
}
