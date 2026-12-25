#include "Camera/KaijuCameraManager.h"
#include "Effects/KaijuEffects.h"
#include "Engine/GameViewportClient.h"
#include "Engine/LocalPlayer.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerController.h"
#include "KaijuUnits.h"
#include "Match/KaijuMatchSubsystem.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterData.h"
#include "Monster/MonsterMovementComponent.h"
#include "Player/KaijuPlayerController.h"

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
	/** In a rival's grip the camera stays mostly with whoever holds it, and comes and goes at this rate per second. */
	constexpr double HolderShare = 0.7;
	constexpr double GripRate = 7.0;
	/** Two bodies need more room than one: the share it steps back by while gripped. */
	constexpr double GripRoom = 0.4;
	/** Metres back for each metre a body reaches ahead of its feet, when it comes at the camera at full speed. */
	constexpr double ComingRoom = 0.9;
	/** The share it steps back by for arms or a head raised as high as they go. */
	constexpr double ReachRoom = 0.3;
	constexpr double RoomRate = 5.0;
	/** A body is this much wider than its radius for a camera that goes through it: arms, and the lens itself. */
	constexpr double LensRoom = 1.6;
	/** Seconds. After a cut walls in the way are gone at once: nobody wants to watch them fade. */
	constexpr double LongAgo = 1.0;
	/** Width over height of the picture that every field of view here is meant for. Wider screens see more at the sides. */
	constexpr double FullScreen = 16.0 / 9.0;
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
	const AKaijuPlayerController* Player = Cast<AKaijuPlayerController>(PCOwner);
	double Black = 0.0;
	if (Match && Match->GetShots().Look(OutVT.POV, Black))
	{
		const bool bCut = Following.IsValid() || Scene != Match->GetShots().GetView();
		if (bCut)
		{
			Fade.Clear();
			Following = nullptr;
			Scene = Match->GetShots().GetView();
			SetGameCameraCutThisFrame();
			for (TActorIterator<AMonsterCharacter> It(GetWorld()); It && PCOwner; ++It)
			{
				PCOwner->HiddenActors.Remove(*It);
			}
		}
		if (const AMonsterCharacter* Focus = Match->GetShots().GetFocus())
		{
			Fade.Update(*Focus, OutVT.POV.Location, bCut ? LongAgo : DeltaTime, Player ? Player->GetIndex() : 0);
		}
		return;
	}
	const AMonsterCharacter* Monster = Cast<AMonsterCharacter>(OutVT.Target);
	if (!Monster || !Monster->GetData() || !PCOwner)
	{
		Super::UpdateViewTargetInternal(OutVT, DeltaTime);
		return;
	}

	const FMonsterCameraStats Stats = Framing(*Monster);
	const FVector Feet = FeetToFollow(*Monster, DeltaTime);
	const bool bCut = Following != Monster || FVector::Dist(Feet, LastFeet) > SnapDistance * Kaiju::Metre;
	if (bCut)
	{
		Fade.Clear();
		Following = Monster;
		Pivot = LastFeet = Feet;
		Lift = 0.0;
		Room = 0.0;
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

	const double WantedFov = KaijuCamera::WantedFieldOfView(Stats, Monster->GetMonsterMovement()->GetHolder() ? 0.0 : Monster->GetVelocity().Size2D() / Kaiju::Metre);
	Fov = FMath::Lerp(WantedFov, Fov, FMath::Exp(-Stats.WidenRate * DeltaTime));

	FRotator Control = PCOwner->GetControlRotation();
	Control.Yaw += TestYaw;
	const double Pitch = FMath::Clamp<double>(FRotator::NormalizeAxis(Control.Pitch), Stats.PitchMin, Stats.PitchMax);
	FVector Camera = Pivot + KaijuCamera::Offset(Stats, Control.Yaw, Pitch, Fov) * (TestDistance * (1.0 + GripRoom * Gripped)) * Kaiju::Metre;

	Camera -= FRotator(0.0, Control.Yaw, 0.0).Vector() * StepBack(*Monster, Feet, Control.Yaw, DeltaTime);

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

	Fade.Update(*Monster, Camera, bCut ? LongAgo : DeltaTime, Player ? Player->GetIndex() : 0, Match && Player && Player->IsLockedOn() ? Match->RivalOf(Monster) : nullptr);
	HideAround(*Monster, Camera);

	OutVT.POV.Location = Camera;
	OutVT.POV.Rotation = FRotator(Pitch + Noise(4) * Now * ShakeTurn + Jolt.At * JoltTurn, Control.Yaw + Noise(5) * Now * ShakeTurn, Noise(6) * Now * ShakeTurn);
	OutVT.POV.FOV = Fov;
	// The engine turns this angle into one up and down, and assumes a 4:3 picture for that unless told.
	OutVT.POV.AspectRatio = FMath::Min(Aspect(), FullScreen);
	OutVT.POV.PerspectiveNearClipPlane = 50.f;
	// Streets rush past close to the camera, and at the engine's strength that hides the fight.
	OutVT.POV.PostProcessBlendWeight = 1.f;
	OutVT.POV.PostProcessSettings.bOverride_MotionBlurAmount = true;
	OutVT.POV.PostProcessSettings.MotionBlurAmount = Blur;
	OutVT.POV.PostProcessSettings.bOverride_MotionBlurMax = true;
	OutVT.POV.PostProcessSettings.MotionBlurMax = MostBlur;
}

FMonsterCameraStats AKaijuCameraManager::Framing(const AMonsterCharacter& Monster) const
{
	return KaijuCamera::Fit(Monster.GetData()->Camera, Aspect());
}

double AKaijuCameraManager::Aspect() const
{
	const ULocalPlayer* Player = PCOwner ? PCOwner->GetLocalPlayer() : nullptr;
	FVector2D Screen(FullScreen, 1.0);
	if (Player && Player->ViewportClient)
	{
		Player->ViewportClient->GetViewportSize(Screen);
	}
	const FVector2D Part = Player ? Screen * Player->Size : Screen;
	return Part.X > 1.0 && Part.Y > 1.0 ? Part.X / Part.Y : FullScreen;
}

FVector AKaijuCameraManager::FeetToFollow(const AMonsterCharacter& Monster, float DeltaTime)
{
	const AMonsterCharacter* Holder = Monster.GetMonsterMovement()->GetHolder();
	const double Wanted = Holder ? HolderShare : 0.0;
	Gripped = Following == &Monster ? FMath::Lerp(Wanted, Gripped, FMath::Exp(-GripRate * DeltaTime)) : Wanted;
	LastHolder = Holder ? Holder->GetFeet() : LastHolder;
	return Gripped > 0.001 ? FMath::Lerp(Monster.GetFeet(), LastHolder, Gripped) : Monster.GetFeet();
}

double AKaijuCameraManager::StepBack(const AMonsterCharacter& Monster, const FVector& Feet, double Yaw, float DeltaTime)
{
	const UMonsterData& Body = *Monster.GetData();
	const UMonsterMovementComponent& Movement = *Monster.GetMonsterMovement();
	const FVector Away = FRotator(0.0, Yaw, 0.0).Vector();
	const double Coming = Movement.GetHolder() ? 0.0 : FMath::Clamp(-(Monster.GetVelocity() | Away) / Kaiju::Metre / Body.Camera.FullSpeed, 0.0, 1.0);
	const bool bReaches = Movement.GetFight().Doing(Movement.GetFightStats(), EMoveKind::Landslide) || Movement.GetFight().Doing(Movement.GetFightStats(), EMoveKind::Unchained);
	const double Wanted = (Coming * Body.Front * ComingRoom + (bReaches ? Body.Camera.Distance * ReachRoom : 0.0)) * Kaiju::Metre;
	Room = FMath::Lerp(Wanted, Room, FMath::Exp(-RoomRate * DeltaTime));
	// Trailing behind is weight when a monster runs away from the camera. When it comes closer it would only cut off its head.
	return Room + FMath::Max(0.0, (Pivot - Feet) | Away);
}

void AKaijuCameraManager::HideAround(const AMonsterCharacter& Monster, const FVector& Camera)
{
	for (TActorIterator<AMonsterCharacter> It(GetWorld()); It; ++It)
	{
		bool bInside = false;
		if (*It != &Monster && It->GetData())
		{
			const FVector Feet = It->GetFeet();
			const FVector Along = It->GetActorForwardVector() * Kaiju::Metre;
			const FVector Level(Camera.X, Camera.Y, Feet.Z);
			bInside = FMath::PointDistToSegment(Level, Feet - Along * It->GetData()->Back, Feet + Along * It->GetData()->Front) < It->GetData()->Radius * LensRoom * Kaiju::Metre
				&& Camera.Z < Feet.Z + It->GetData()->Height * Kaiju::Metre;
		}
		if (bInside)
		{
			PCOwner->HiddenActors.AddUnique(*It);
		}
		else
		{
			PCOwner->HiddenActors.Remove(*It);
		}
	}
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
