#include "Tests/Arena.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "Camera/CameraFade.h"
#include "Camera/CameraRules.h"
#include "EngineUtils.h"

using namespace KaijuTest;

KAIJU_WORLD_TEST(FKaijuStandTest, "Stand")

bool FKaijuStandTest::RunTest(const FString&)
{
	FArena Arena;
	if (!Arena.Start(*this)) { return false; }
	for (EMonsterKind Kind : { EMonsterKind::Golem, EMonsterKind::Fenrir })
	{
		const AMonsterCharacter* Monster = Arena.Add(Kind, FVector(0, Kind == EMonsterKind::Golem ? 0 : 100, 0));
		TestTrue(TEXT("Stands on the ground"), Monster->GetMonsterMovement()->IsMovingOnGround());
		TestEqual(TEXT("Feet at street level, in cm"), Monster->GetFeet().Z, 0.0, 5.0);
		TestEqual(TEXT("Stays put"), Speed(Monster), 0.0, 0.01);
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuRunTest, "Run")

bool FKaijuRunTest::RunTest(const FString&)
{
	FArena Arena;
	if (!Arena.Start(*this)) { return false; }

	AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem);
	AMonsterCharacter* Fenrir = Arena.Add(EMonsterKind::Fenrir, FVector(0, 200, 0));
	const auto Forward = [](AMonsterCharacter* Monster) { return [Monster] { Monster->AddMovementInput(FVector::ForwardVector); }; };

	Golem->GetMonsterMovement()->SetSprint(true);
	TestEqual(TEXT("Golem reaches 25 m/s in 2.5 s"), Arena.TimeUntil([&] { return Speed(Golem) >= 24.9; }, Forward(Golem)), 2.5, 0.1);
	TestEqual(TEXT("Golem stops in 1.5 s"), Arena.TimeUntil([&] { return Speed(Golem) < 0.05; }, [] {}), 1.5, 0.1);

	Fenrir->GetMonsterMovement()->SetSprint(true);
	const double ToTop = Arena.TimeUntil([&] { return Speed(Fenrir) >= 61.9; }, Forward(Fenrir));
	TestEqual(TEXT("Fenrir reaches 62 m/s through three gears"), ToTop, 3.0, 0.15);
	TestEqual(TEXT("In third gear"), Fenrir->GetMonsterMovement()->GetMoveState().Gear, 3);
	return true;
}

KAIJU_WORLD_TEST(FKaijuWallTest, "Wall")

bool FKaijuWallTest::RunTest(const FString&)
{
	FArena Arena;
	if (!Arena.Start(*this)) { return false; }
	Arena.AddBox(FVector(120, 0, 100), FVector(20, 400, 200), ECC_Building);

	AMonsterCharacter* Fenrir = Arena.Add(EMonsterKind::Fenrir);
	Fenrir->GetMonsterMovement()->SetSprint(true);
	const FVector AlmostStraight = FRotator(0, 3, 0).Vector();
	Arena.Run(6.0, [&] { Fenrir->AddMovementInput(AlmostStraight); });
	TestTrue(TEXT("The wall holds"), Fenrir->GetFeet().X < 110.0 * Kaiju::Metre);
	TestTrue(TEXT("Still faces the wall"), FMath::Abs(Fenrir->GetActorRotation().Yaw) < 10.0);
	TestTrue(TEXT("Doesn't skate along it"), Speed(Fenrir) < 5.0);
	TestEqual(TEXT("Pushing against a wall is not sprinting"), Fenrir->GetMonsterMovement()->GetMoveState().Gear, 0);
	return true;
}

KAIJU_WORLD_TEST(FKaijuGroundOnlyGearsTest, "Gears")

bool FKaijuGroundOnlyGearsTest::RunTest(const FString&)
{
	FArena Arena;
	if (!Arena.Start(*this)) { return false; }
	AMonsterCharacter* Fenrir = Arena.Add(EMonsterKind::Fenrir);
	UMonsterMovementComponent* Movement = Fenrir->GetMonsterMovement();
	Movement->SetSprint(true);
	Fenrir->LaunchCharacter(FVector(6000, 0, 4000), true, true);
	Arena.Run(1.0, [&] { Fenrir->AddMovementInput(FVector::ForwardVector); });
	TestTrue(TEXT("Still in the air"), Movement->IsFalling());
	TestEqual(TEXT("Flying fills no gears"), Movement->GetMoveState().Gear, 0);
	TestEqual(TEXT("Not even partly"), Movement->GetMoveState().GearFill, 0.0);

	FArena Heap;
	if (!Heap.Start(*this)) { return false; }
	Heap.AddBox(FVector(260, 0, 0), FVector(60, 200, 1), ECC_Rubble);
	AMonsterCharacter* Runner = Heap.Add(EMonsterKind::Fenrir);
	Runner->GetMonsterMovement()->SetSprint(true);
	int32 Best = 0, OnHeap = -1;
	Heap.Run(8.0, [&]
	{
		Runner->AddMovementInput(FVector::ForwardVector);
		Best = FMath::Max(Best, Runner->GetMonsterMovement()->GetMoveState().Gear);
		if (OnHeap < 0 && Runner->GetFeet().X > 260.0 * Kaiju::Metre) { OnHeap = Runner->GetMonsterMovement()->GetMoveState().Gear; }
	});
	TestEqual(TEXT("Third gear on the open street"), Best, 3);
	TestEqual(TEXT("Rubble takes every gear"), OnHeap, 0);
	return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FKaijuCameraTest, "Kaiju.Rules.Camera", EAutomationTestFlags_ApplicationContextMask | EAutomationTestFlags::ProductFilter)

bool FKaijuCameraTest::RunTest(const FString&)
{
	for (EMonsterKind Kind : { EMonsterKind::Golem, EMonsterKind::Fenrir })
	{
		const UMonsterData* Data = UMonsterData::MakeStarting(Kind);
		const FMonsterCameraStats& Stats = Data->Camera;
		// Angle of a point on the monster's middle above the centre of the view, against half the view's height on 16:9.
		const auto Height = [&](double Metres, double Pitch, double Fov)
		{
			const FVector ToPoint = FVector(0, 0, Metres) - KaijuCamera::Offset(Stats, 0.0, Pitch, Fov);
			const double HalfView = FMath::Atan(FMath::Tan(FMath::DegreesToRadians(Fov * 0.5)) * 9.0 / 16.0);
			return FMath::Tan(ToPoint.Rotation().Pitch * UE_PI / 180.0 - FMath::DegreesToRadians(Pitch)) / FMath::Tan(HalfView);
		};
		for (double Pitch : { (double)Stats.PitchMin, 0.0, (double)Stats.RestPitch })
		{
			const double Head = Height(Data->Height, Pitch, Stats.FieldOfView), Feet = Height(0.0, Pitch, Stats.FieldOfView);
			TestTrue(FString::Printf(TEXT("%s in frame at pitch %.0f: feet %.2f, head %.2f"), *Data->DisplayName.ToString(), Pitch, Feet, Head), Head < 1.0 && Feet > -1.0);
		}
		TestTrue(TEXT("Sits below the monster's middle and looks up"), Stats.KneeHeight < Data->Height * 0.35f && Stats.RestPitch > 0.f);

		const double Fast = KaijuCamera::WantedFieldOfView(Stats, Stats.FullSpeed);
		const double Shrink = (Height(Data->Height, Stats.RestPitch, Fast) - Height(0.0, Stats.RestPitch, Fast))
			/ (Height(Data->Height, Stats.RestPitch, Stats.FieldOfView) - Height(0.0, Stats.RestPitch, Stats.FieldOfView));
		TestTrue(FString::Printf(TEXT("Still big at full speed: %.2f"), Shrink), Fast > Stats.FieldOfView && Shrink > 0.8);

		// Her head is far ahead of her feet when she turns towards the camera, and whoever is held up is high above.
		const double HalfView = KaijuCamera::HalfViewUp(Stats.FieldOfView, 16.0 / 9.0);
		for (const FVector& Head : { FVector(0.0, 0, Data->Height), FVector(-Data->Front, 0, Data->Height + 3.0), FVector(20.0, 0, 78.0) })
		{
			const FVector At = Head - KaijuCamera::Offset(Stats, 0.0, Stats.RestPitch, Stats.FieldOfView);
			const FHeadRoom Room = KaijuCamera::HeadRoom({ FVector2D(At.X, At.Z) }, Stats.RestPitch, HalfView);
			const double Seen = FMath::Tan(FMath::Atan2(At.Z, At.X + Room.Back) - FMath::DegreesToRadians(Stats.RestPitch + Room.Tilt)) / FMath::Tan(FMath::DegreesToRadians(HalfView));
			TestTrue(FString::Printf(TEXT("%s: a head at %.0f, %.0f stays in the picture at %.2f with %.0f degrees and %.0f m"), *Data->DisplayName.ToString(), Head.X, Head.Z, Seen, Room.Tilt, Room.Back),
				Seen < 0.86 && Room.Tilt <= 8.0 && Room.Back < 45.0);
		}
	}

	double At[2] = {};
	const int32 Rates[2] = { 30, 120 };
	for (int32 R = 0; R < 2; ++R)
	{
		for (int32 I = 0; I < Rates[R] * 2; ++I)
		{
			At[R] = KaijuCamera::Follow(At[R], 62.0 * I / Rates[R], 62.0 * (I + 1) / Rates[R], 6.0, 1.0 / Rates[R]);
		}
	}
	TestEqual(TEXT("Same lag at 30 and 120 frames per second"), At[0], At[1], 0.001);
	return true;
}

KAIJU_WORLD_TEST(FKaijuTurnRateTest, "TurnOnSpot")

bool FKaijuTurnRateTest::RunTest(const FString&)
{
	double Took[2] = {};
	const int32 Rates[2] = { 20, 60 };
	for (int32 R = 0; R < 2; ++R)
	{
		FArena Arena;
		if (!Arena.Start(*this)) { return false; }
		AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem);
		while (FMath::Abs(Golem->GetActorRotation().Yaw) < 100.0 && Took[R] < 10.0)
		{
			Golem->AddMovementInput(FVector(-1.0, 0.01, 0.0));
			Arena.Wrapper.TickTestWorld(1.f / Rates[R]);
			Took[R] += 1.0 / Rates[R];
		}
	}
	TestEqual(TEXT("Turns as fast at 20 frames per second as at 60"), Took[0], Took[1], 0.12);
	return true;
}

KAIJU_WORLD_TEST(FKaijuFadeTest, "Fade")

bool FKaijuFadeTest::RunTest(const FString&)
{
	FArena Arena;
	if (!Arena.Start(*this)) { return false; }
	Arena.AddBox(FVector(-40, 0, 30), FVector(20, 30, 60), ECC_Building);
	Arena.AddBox(FVector(60, 0, 30), FVector(20, 30, 60), ECC_Building);
	const AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem);

	TArray<AActor*> Buildings;
	for (TActorIterator<AActor> It(Arena.Wrapper.GetTestWorld()); It; ++It)
	{
		const UPrimitiveComponent* Root = Cast<UPrimitiveComponent>(It->GetRootComponent());
		if (Root && Root->GetCollisionObjectType() == ECC_Building) { Buildings.Add(*It); }
	}
	if (!TestEqual(TEXT("Two buildings"), Buildings.Num(), 2)) { return false; }
	Buildings.Sort([](const AActor& A, const AActor& B) { return A.GetActorLocation().X < B.GetActorLocation().X; });

	FCameraFade Fade;
	const FVector Behind = FVector(-80, 0, 12.5) * Kaiju::Metre, Aside = FVector(0, -80, 12.5) * Kaiju::Metre;
	for (int32 I = 0; I < 30; ++I) { Fade.Update(*Golem, Behind, 1.0 / 60.0); }
	TestTrue(TEXT("The building in the way fades"), Fade.FadeOf(Buildings[0]) > 0.8);
	TestEqual(TEXT("The one behind the monster stays solid"), Fade.FadeOf(Buildings[1]), 0.0);
	for (int32 I = 0; I < 60; ++I) { Fade.Update(*Golem, Aside, 1.0 / 60.0); }
	TestEqual(TEXT("It comes back once the view is clear"), Fade.FadeOf(Buildings[0]), 0.0);

	// Swinging round at 240 m/s, it must be gone when the camera gets behind it: from y = 40 on, it hides his chest.
	Fade.Clear();
	double Y = 200.0;
	for (; Y > 40.0; Y -= 4.0) { Fade.Update(*Golem, FVector(-80, Y, 12.5) * Kaiju::Metre, 1.0 / 60.0); }
	TestTrue(FString::Printf(TEXT("A camera on the move clears its view in time (%.2f)"), Fade.FadeOf(Buildings[0])), Fade.FadeOf(Buildings[0]) > 0.95);
	return true;
}

#endif
