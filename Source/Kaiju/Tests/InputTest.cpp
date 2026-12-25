#include "Arena.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "Engine/LocalPlayer.h"
#include "EnhancedInputSubsystems.h"
#include "GenericPlatform/GenericPlatformInputDeviceMapper.h"
#include "Match/KaijuMatchSubsystem.h"
#include "Match/KaijuSession.h"
#include "Player/KaijuControls.h"
#include "Player/KaijuPlayerController.h"

using namespace KaijuTest;

namespace
{
	/** Somebody at the devices. What they do goes through the engine's settings and the table of keys, as it does in the game. */
	struct FHands
	{
		FArena& Arena;
		AMonsterCharacter* Monster = nullptr;
		AKaijuPlayerController* Player = nullptr;
		ULocalPlayer* Someone = nullptr;

		FHands(FArena& InArena, EMonsterKind Kind) : Arena(InArena)
		{
			Monster = Arena.Add(Kind);
			Someone = NewObject<ULocalPlayer>(GEngine);
			Someone->PlayerAdded(nullptr, IPlatformInputDeviceMapper::Get().GetPrimaryPlatformUser());
			Player = Arena.Wrapper.GetTestWorld()->SpawnActor<AKaijuPlayerController>();
			Player->SetPlayer(Someone);
			Player->Possess(Monster);
			// The engine does this at the end of a frame of the whole game, and here there is none.
			FModifyContextOptions AtOnce;
			AtOnce.bForceImmediately = true;
			Someone->GetSubsystem<UEnhancedInputLocalPlayerSubsystem>()->RequestRebuildControlMappings(AtOnce);
			Arena.Run(0.1);
		}

		~FHands()
		{
			Player->Destroy();
			Someone->PlayerController = nullptr;
			Someone->PlayerRemoved();
		}

		void Do(const FKey& Key, EInputEvent Event)
		{
			Player->InputKey(FInputKeyEventArgs(nullptr, IPlatformInputDeviceMapper::Get().GetDefaultInputDevice(), Key, Event, FPlatformTime::Cycles64()));
		}

		/** Counts of the mouse, or how far a stick is pushed. */
		void Move(const FKey& Axis, double Amount)
		{
			Player->InputKey(FInputKeyEventArgs(nullptr, IPlatformInputDeviceMapper::Get().GetDefaultInputDevice(), Axis, (float)Amount, Arena.Frame, 1, FPlatformTime::Cycles64()));
		}

		bool IsPressed(EMonsterMove Button) const { return Monster->GetMonsterMovement()->GetFight().IsPressed(Button); }
		/** Where it walks to, as long as its speed in m/s */
		FVector2D Walk() const { return FVector2D(Monster->GetVelocity()) / Kaiju::Metre; }
	};
}

KAIJU_WORLD_TEST(FKaijuKeysTest, "Input.Moves")
bool FKaijuKeysTest::RunTest(const FString&)
{
	FArena Arena;
	if (!Arena.Start(*this))
	{
		return false;
	}
	FHands Hands(Arena, EMonsterKind::Golem);
	for (int32 I = 0; I < MonsterMoves; ++I)
	{
		const FKaijuKeys& Keys = KaijuControls::KeysOf((EKaijuControl)I);
		for (const FKey& Key : { Keys.Keyboard, Keys.Keyboard2, Keys.Pad })
		{
			if (Key.IsValid())
			{
				Hands.Do(Key, IE_Pressed);
				Arena.Run(0.05);
				TestTrue(Key.ToString() + TEXT(" is move ") + FString::FromInt(I), Hands.IsPressed((EMonsterMove)I));
				Hands.Do(Key, IE_Released);
				Arena.Run(0.05);
				TestFalse(Key.ToString() + TEXT(" lets go of it"), Hands.IsPressed((EMonsterMove)I));
			}
		}
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuWalkKeysTest, "Input.Walk")
bool FKaijuWalkKeysTest::RunTest(const FString&)
{
	FArena Arena;
	if (!Arena.Start(*this))
	{
		return false;
	}
	FHands Hands(Arena, EMonsterKind::Fenrir);
	const TTuple<FKey, FKey, float, FVector2D> Ways[] =
	{
		{ EKeys::W, EKeys::Gamepad_LeftY, 1.f, FVector2D(1.0, 0.0) },
		{ EKeys::S, EKeys::Gamepad_LeftY, -1.f, FVector2D(-1.0, 0.0) },
		{ EKeys::D, EKeys::Gamepad_LeftX, 1.f, FVector2D(0.0, 1.0) },
		{ EKeys::A, EKeys::Gamepad_LeftX, -1.f, FVector2D(0.0, -1.0) }
	};
	for (const TTuple<FKey, FKey, float, FVector2D>& Way : Ways)
	{
		// She needs a moment to turn around.
		Hands.Do(Way.Get<0>(), IE_Pressed);
		Arena.Run(2.5);
		TestTrue(Way.Get<0>().ToString() + TEXT(" walks that way"), (Hands.Walk() | Way.Get<3>()) > FMath::Max(1.0, Hands.Walk().Size() * 0.95));
		Hands.Do(Way.Get<0>(), IE_Released);
		Arena.Run(2.0);
		TestTrue(Way.Get<0>().ToString() + TEXT(" stops"), Hands.Walk().Size() < 0.5);

		Arena.Run(2.5, [&] { Hands.Move(Way.Get<1>(), Way.Get<2>()); });
		TestTrue(Way.Get<1>().ToString() + TEXT(" walks that way"), (Hands.Walk() | Way.Get<3>()) > FMath::Max(1.0, Hands.Walk().Size() * 0.95));
		Hands.Move(Way.Get<1>(), 0.f);
		Arena.Run(2.0);
		TestTrue(Way.Get<1>().ToString() + TEXT(" stops"), Hands.Walk().Size() < 0.5);
	}

	const FKaijuKeys& Sprint = KaijuControls::KeysOf(EKaijuControl::Sprint);
	Hands.Do(EKeys::W, IE_Pressed);
	Arena.Run(2.5);
	const double Slow = Hands.Walk().Size();
	for (const FKey& Key : { Sprint.Keyboard, Sprint.Pad })
	{
		Hands.Do(Key, IE_Pressed);
		Arena.Run(3.0);
		TestTrue(Key.ToString() + TEXT(" runs"), Hands.Walk().Size() > Slow * 1.3);
		Hands.Do(Key, IE_Released);
		Arena.Run(3.0);
		TestEqual(Key.ToString() + TEXT(" slows down again"), Hands.Walk().Size(), Slow, 1.0);
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuLookTest, "Input.Look")
bool FKaijuLookTest::RunTest(const FString&)
{
	for (const float Frame : { 1.f / 30.f, 1.f / 120.f })
	{
		FArena Arena;
		Arena.Frame = Frame;
		if (!Arena.Start(*this))
		{
			return false;
		}
		FHands Hands(Arena, EMonsterKind::Golem);
		// The player of this computer may have changed it.
		const UKaijuSession* Session = Arena.Wrapper.GetTestWorld()->GetGameInstance()->GetSubsystem<UKaijuSession>();
		const double Setting = Session ? Session->GetSave().LookSpeed : 1.0;
		const auto TurnedBy = [&](double Seconds, TFunctionRef<void()> EachStep)
		{
			const double Before = Hands.Player->GetControlRotation().Yaw;
			Arena.Run(Seconds, EachStep);
			return FMath::FindDeltaAngleDegrees(Before, Hands.Player->GetControlRotation().Yaw) / Setting;
		};

		// Most mice give 800 counts for each inch, or more. Half a turn shouldn't take the whole desk, nor a twitch.
		Hands.Move(EKeys::MouseX, 400.0);
		const double Inch = TurnedBy(0.2, [] {}) * 2.0;
		TestTrue(FString::Printf(TEXT("An inch of mouse turns by %.0f degrees"), Inch), Inch > 30.0 && Inch < 100.0);
		// The same way in many small steps
		const double Slowly = TurnedBy(0.5, [&] { Hands.Move(EKeys::MouseX, 400.0 * Frame / 0.5); }) * 2.0;
		TestEqual(TEXT("However fast the hand is"), Slowly, Inch, Inch * 0.05);

		const double Stick = TurnedBy(1.0, [&] { Hands.Move(EKeys::Gamepad_RightX, 1.0); });
		TestTrue(FString::Printf(TEXT("A second of stick turns by %.0f degrees"), Stick), Stick > 100.0 && Stick < 180.0);
		Hands.Move(EKeys::Gamepad_RightX, 0.0);
		Arena.Run(0.1);
		TestEqual(TEXT("And stops"), TurnedBy(0.5, [] {}), 0.0, 0.01);

		for (const double Way : { 1.0, -1.0 })
		{
			// All at once, as after a long frame
			Hands.Move(EKeys::MouseY, Way * 6000.0);
			Arena.Run(0.1);
			const FMonsterCameraStats& Camera = Hands.Monster->GetData()->Camera;
			TestEqual(TEXT("Up is up and down is down, however far"), FRotator::NormalizeAxis(Hands.Player->GetControlRotation().Pitch), Way > 0.0 ? (double)Camera.PitchMax : (double)Camera.PitchMin, 0.1);
		}
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuNudgeTest, "Input.Nudge")
bool FKaijuNudgeTest::RunTest(const FString&)
{
	for (const float Frame : { 1.f / 30.f, 1.f / 120.f })
	{
		FArena Arena;
		Arena.Frame = Frame;
		if (!Arena.Start(*this))
		{
			return false;
		}
		FHands Hands(Arena, EMonsterKind::Golem);
		AMonsterCharacter* Rival = Arena.Add(EMonsterKind::Fenrir, FVector(120, 0, 0));
		UKaijuMatchSubsystem* Match = Arena.Wrapper.GetTestWorld()->GetSubsystem<UKaijuMatchSubsystem>();
		Match->SetMonster(EMonsterKind::Golem, Hands.Monster);
		Match->SetMonster(EMonsterKind::Fenrir, Rival);
		// Degrees she is to the right of where he looks. The camera stands far behind him, so up to InView she is in the picture beside him.
		constexpr double InView = 45.0;
		const auto Off = [&]
		{
			const FVector To = Rival->GetActorLocation() - Hands.Monster->GetActorLocation();
			return FMath::FindDeltaAngleDegrees(Hands.Player->GetControlRotation().Yaw, To.Rotation().Yaw);
		};
		const auto PutAt = [&](const FVector2D& Metres) { Rival->SetActorLocation(FVector(Metres * Kaiju::Metre, Rival->GetActorLocation().Z), false, nullptr, ETeleportType::TeleportPhysics); };
		const FKey Lock = KaijuControls::KeysOf(EKaijuControl::LockOn).Keyboard;
		Hands.Do(Lock, IE_Pressed);
		Hands.Do(Lock, IE_Released);
		Arena.Run(3.0);
		TestTrue(TEXT("The lock-on keeps her in the picture"), FMath::Abs(Off()) < InView);

		// Four clicks a second, and each one moves the mouse a little.
		PutAt(FVector2D(0, 120));
		double Clicks = 0.0, Way = 1.0;
		Arena.Run(3.0, [&]
		{
			if ((Clicks += Frame) >= 0.25)
			{
				Clicks = 0.0;
				Hands.Move(EKeys::MouseX, (Way *= -1.0) * 8.0);
			}
		});
		TestTrue(TEXT("Not even a hand that clicks fast stops it"), FMath::Abs(Off()) < InView);

		// Whoever looks somewhere else means it, and has time to see it.
		const UKaijuSession* Session = Arena.Wrapper.GetTestWorld()->GetGameInstance()->GetSubsystem<UKaijuSession>();
		Hands.Move(EKeys::MouseX, (Off() > 0.0 ? -1100.0 : 1100.0) / (Session ? Session->GetSave().LookSpeed : 1.0));
		Arena.Run(0.1);
		const double Looked = Off();
		TestTrue(TEXT("The mouse looks away from her"), FMath::Abs(Looked) > InView + 20.0);
		Arena.Run(1.5);
		TestEqual(TEXT("And the view stays there"), Off(), Looked, 1.0);
		Arena.Run(4.0);
		TestTrue(TEXT("Until it comes back to her by itself"), FMath::Abs(Off()) < InView);
	}
	return true;
}

#endif
