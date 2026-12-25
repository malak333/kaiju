#include "Camera/KaijuCameraManager.h"
#include "Body/MonsterBodyComponent.h"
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
	/** Metres of rock or fur round a joint, and from a wolf's head to the tip of her nose */
	constexpr double Flesh = 4.0;
	constexpr double Muzzle = 11.0;
	/** Room for a head is made quickly and given back slowly, or the picture would nod with every step. Per second. */
	constexpr double RoomRate = 9.0;
	constexpr double RoomReturns = 1.2;
	/** Metres between two monsters within which a rival the view is locked on to is kept whole, too */
	constexpr double Together = 90.0;
	/** Degrees it looks down for someone in front of the own monster, and how quickly */
	constexpr double MostClimb = 22.0;
	constexpr double ClimbRate = 3.0;
	constexpr double ClimbReturns = 1.5;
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
		Room = FHeadRoom();
		Climb = 0.0;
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
	const double Far = TestDistance * (1.0 + GripRoom * Gripped) * Kaiju::Metre;
	double Pitch = FMath::Clamp<double>(FRotator::NormalizeAxis(Control.Pitch), Stats.PitchMin, Stats.PitchMax);
	Pitch -= LookOver(*Monster, Pivot + KaijuCamera::Offset(Stats, Control.Yaw, Pitch, Fov) * Far, DeltaTime);
	FVector Camera = Pivot + KaijuCamera::Offset(Stats, Control.Yaw, Pitch, Fov) * Far;

	const FVector Away = FRotator(0.0, Control.Yaw, 0.0).Vector();
	const AMonsterCharacter* Rival = Match && Player && Player->IsLockedOn() ? Match->RivalOf(Monster) : nullptr;
	// Trailing behind is weight when a monster runs away from the camera. When it comes closer it would only cut off its head.
	Camera -= Away * FMath::Max(0.0, (Pivot - Feet) | Away);
	KeepWhole(*Monster, Rival, Camera, FRotator(Pitch, Control.Yaw, 0.0), bCut ? LongAgo : DeltaTime);
	Camera -= Away * Room.Back * Kaiju::Metre;
	Pitch += Room.Tilt;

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

	Fade.Update(*Monster, Camera, bCut ? LongAgo : DeltaTime, Player ? Player->GetIndex() : 0, Rival);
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

double AKaijuCameraManager::LookOver(const AMonsterCharacter& Monster, const FVector& Camera, float DeltaTime)
{
	double Wanted = 0.0;
	const FVector Feet = Monster.GetFeet();
	const FVector Eye(Camera.X, Camera.Y, Feet.Z);
	for (TActorIterator<AMonsterCharacter> It(GetWorld()); It; ++It)
	{
		// Whoever is taller can't be looked over, and in a grip the two belong together.
		if (*It == &Monster || !It->GetData() || It->GetData()->Height > Monster.GetData()->Height || Gripped > 0.1 || It->GetMonsterMovement()->GetHolder() == &Monster)
		{
			continue;
		}
		const FVector Along = It->GetActorForwardVector() * Kaiju::Metre;
		const FVector At(FVector2D(It->GetFeet()), Feet.Z);
		FVector OnLine, OnBody;
		FMath::SegmentDistToSegment(Eye, Feet, At - Along * It->GetData()->Back, At + Along * It->GetData()->Front, OnLine, OnBody);
		const double Gap = FVector::Dist(OnLine, OnBody) / Kaiju::Metre - It->GetData()->Radius - Monster.GetData()->Radius * 0.5;
		const double Share = FVector::Dist(Eye, OnLine) / FMath::Max(1.0, FVector::Dist(Eye, Feet));
		Wanted = FMath::Max(Wanted, (1.0 - FMath::SmoothStep(0.0, 8.0, Gap)) * (1.0 - FMath::SmoothStep(0.84, 0.97, Share)));
	}
	Climb = FMath::Lerp(Wanted, Climb, FMath::Exp(-(Wanted > Climb ? ClimbRate : ClimbReturns) * DeltaTime));
	return Climb * MostClimb;
}

void AKaijuCameraManager::KeepWhole(const AMonsterCharacter& Monster, const AMonsterCharacter* Rival, const FVector& Camera, const FRotator& View, float DeltaTime)
{
	const FVector Away = FRotator(0.0, View.Yaw, 0.0).Vector();
	const FVector Side = FVector::CrossProduct(FVector::UpVector, Away);
	const double HalfWidth = FMath::Tan(FMath::DegreesToRadians(Fov * 0.5));
	TArray<FVector2D, TInlineAllocator<64>> Points;
	const auto Add = [&](const AMonsterCharacter& One)
	{
		const FTransform Place(FRotator(0.0, One.GetActorRotation().Yaw, 0.0), One.GetFeet());
		const auto Point = [&](const FVector& Spot, double Round)
		{
			const FVector At = (Place.TransformPosition(Spot * Kaiju::Metre) - Camera) / Kaiju::Metre;
			const double Ahead = At | Away;
			// What is out of the picture at the side doesn't come in by looking up.
			if (Ahead > 5.0 && FMath::Abs(At | Side) < Ahead * HalfWidth * 1.1)
			{
				Points.Emplace(Ahead, At.Z + Round);
			}
		};
		const FMonsterStance& Stance = One.GetBody()->GetMotion().GetStance();
		for (const FVector& Joint : Stance.Joints)
		{
			Point(Joint, Flesh);
		}
		const int32 Head = One.GetBody()->GetMotion().GetRig().Find(TEXT("head"));
		if (Stance.Joints.IsValidIndex(Head) && One.GetData()->Front > One.GetData()->Radius)
		{
			Point(Stance.Joints[Head] + Stance.Turns[Head].RotateVector(FVector(Muzzle, 0, 0)), 1.0);
		}
	};
	Add(Monster);
	const auto Holds = [](const AMonsterCharacter& One, const AMonsterCharacter& Other) { return Other.GetMonsterMovement()->GetHolder() == &One; };
	for (TActorIterator<AMonsterCharacter> It(GetWorld()); It; ++It)
	{
		if (*It != &Monster && It->GetBody() && (Holds(Monster, **It) || Holds(**It, Monster) || (*It == Rival && FVector::Dist2D(It->GetFeet(), Monster.GetFeet()) < Together * Kaiju::Metre)))
		{
			Add(**It);
		}
	}
	const FHeadRoom Wanted = KaijuCamera::HeadRoom(Points, View.Pitch, KaijuCamera::HalfViewUp(Fov, FMath::Min(Aspect(), FullScreen)));
	const auto Go = [DeltaTime](double& Now, double Goal) { Now = FMath::Lerp(Goal, Now, FMath::Exp(-(Goal > Now ? RoomRate : RoomReturns) * DeltaTime)); };
	Go(Room.Tilt, Wanted.Tilt);
	Go(Room.Back, Wanted.Back);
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
