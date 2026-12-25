#include "Tests/CityArena.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "City/CityData.h"
#include "City/MooredShip.h"
#include "City/RubblePile.h"
#include "Effects/KaijuEffects.h"
#include "Effects/KaijuSpray.h"
#include "Rules/HitRules.h"

using namespace KaijuTest;

namespace
{
	FBuildingFall FallOf(double Height, double Push)
	{
		const FBuildingFallStats Stats;
		FBuildingHit Hit;
		Hit.Push = Push;
		Hit.Height = 30.0;
		FBuildingFall Fall;
		Fall.Height = Height;
		Fall.StartSpeed = KaijuRules::FallStartSpeed(Stats, Hit, Height);
		return Fall;
	}

	/** Seconds from the end of the warning until it lies flat */
	double FallTime(FBuildingFall Fall)
	{
		const FBuildingFallStats Stats;
		while (Fall.Angle < UE_DOUBLE_HALF_PI && Fall.Time < 60.0)
		{
			Fall.Advance(Stats);
		}
		return Fall.Time - Fall.WarnTime;
	}
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FKaijuFallTest, "Kaiju.Rules.Fall", EAutomationTestFlags_ApplicationContextMask | EAutomationTestFlags::ProductFilter)

bool FKaijuFallTest::RunTest(const FString&)
{
	FString Times;
	for (const double Height : { 25.0, 40.0, 60.0, 90.0, 120.0, 150.0, 200.0, 250.0 })
	{
		const double Soft = FallTime(FallOf(Height, 14.0)), Hard = FallTime(FallOf(Height, 105.0));
		Times += FString::Printf(TEXT("  %.0f m %.1f/%.1f s"), Height, Soft, Hard);
		TestTrue(FString::Printf(TEXT("%.0f m falls in 2 to 4 s after a normal hit"), Height), FallTime(FallOf(Height, 60.0)) > 1.4 && Soft < 4.5);
		TestTrue(FString::Printf(TEXT("%.0f m falls faster after a hard hit"), Height), Hard < Soft * 0.85);
	}
	AddInfo(TEXT("Falls after a light and a full-speed hit:") + Times);
	TestTrue(TEXT("Taller falls slower"), FallTime(FallOf(200.0, 60.0)) > FallTime(FallOf(60.0, 60.0)) * 1.3);

	FFootprint Print;
	Print.Half = FVector2D(20.0, 15.0);
	const FFallingPiece Piece = KaijuRules::MakePiece(Print, FVector2D(1.0, 0.0), 100.0, 12.0);
	TestEqual(TEXT("Hinges on its edge"), Piece.Hinge.X, 20.0, 1e-6);
	TestTrue(TEXT("Comes to rest on the street"), Piece.Cut + Piece.Length * FMath::Cos(Piece.LandingAngle()) < 0.01);
	TestTrue(TEXT("Reaches a tall thing earlier than a low one"), Piece.AngleAtContact(30.0, 80.0) < Piece.AngleAtContact(30.0, 20.0));
	TestTrue(TEXT("Never reaches what is too far"), Piece.AngleAtContact(95.0, 80.0) < 0.0);
	FFootprint Beside = Print;
	Beside.Center = FVector2D(50.0, 40.0);
	TestTrue(TEXT("Falls past what stands beside its way"), Piece.AheadTo(Beside) < 0.0);
	Beside.Center = FVector2D(-50.0, 0.0);
	TestTrue(TEXT("And what stands behind it"), Piece.AheadTo(Beside) < 0.0);
	Beside.Center = FVector2D(60.0, 10.0);
	TestEqual(TEXT("Meets what stands in its way"), Piece.AheadTo(Beside), 20.0, 1e-6);

	FBuildingToughness Weak, Medium;
	Medium.SpeedLoss = 30.f;
	TestTrue(TEXT("Through a weak one at 20 m/s, not through a medium one"), KaijuRules::GoesThrough(Weak, 20.0) && !KaijuRules::GoesThrough(Medium, 20.0));
	const auto Meet = [](EBuildingClass A, EBuildingClass B, bool bSurvives, int32 Chain) { return KaijuRules::MeetBuilding(A, B, bSurvives, Chain, 3); };
	TestTrue(TEXT("A weaker building is knocked over"), Meet(EBuildingClass::Medium, EBuildingClass::Weak, false, 1) == EFallMeeting::KnocksOver);
	TestTrue(TEXT("An equal one holds"), Meet(EBuildingClass::Medium, EBuildingClass::Medium, true, 1) == EFallMeeting::Held);
	TestTrue(TEXT("Unless it is done for"), Meet(EBuildingClass::Medium, EBuildingClass::Medium, false, 2) == EFallMeeting::KnocksOver);
	TestTrue(TEXT("A stronger one stops it"), Meet(EBuildingClass::Weak, EBuildingClass::Strong, true, 1) == EFallMeeting::Stopped);
	TestTrue(TEXT("After three it ends"), Meet(EBuildingClass::Medium, EBuildingClass::Weak, false, 3) == EFallMeeting::Stopped);
	return true;
}

KAIJU_WORLD_TEST(FKaijuThroughTest, "ThroughBuildings")

bool FKaijuThroughTest::RunTest(const FString&)
{
	// The plan's goal: a hard launch carries Fenrir through two weak buildings and into a strong one.
	FArena Arena;
	if (!Arena.Start(*this)) { return false; }
	ADestructibleBuilding* First = Put(Arena, EBuildingClass::Weak, FVector(50, 0, 0));
	ADestructibleBuilding* Second = Put(Arena, EBuildingClass::Weak, FVector(92, 0, 0));
	ADestructibleBuilding* Tower = Put(Arena, EBuildingClass::Strong, FVector(140, 0, 0), 0.0, FVector2D(42, 46));
	AMonsterCharacter* Fenrir = Arena.Add(EMonsterKind::Fenrir);
	TArray<double> Hurt;
	double Health = Fenrir->GetHealth();
	Throw(Fenrir, FVector(85, 0, 24));
	Arena.Run(4.0, [&]
	{
		if (Fenrir->GetHealth() < Health)
		{
			Hurt.Add(Health - Fenrir->GetHealth());
			Health = Fenrir->GetHealth();
		}
	});
	const double X = Fenrir->GetFeet().X / Kaiju::Metre;
	FString Costs;
	for (const double One : Hurt) { Costs += FString::Printf(TEXT(" %.0f"), One); }
	AddInfo(FString::Printf(TEXT("Crashes cost%s; stops at %.0f m, tower face at 119 m"), *Costs, X));
	TestTrue(TEXT("Both weak ones come down"), !First->IsStanding() && !Second->IsStanding());
	TestTrue(TEXT("The tower stands and is hit"), Tower->IsStanding() && Tower->GetHealth() < 700.0);
	TestTrue(TEXT("It stops her dead"), X > 100.0 && X < 113.0);
	TestTrue(TEXT("Each crash is softer than the one before"), Hurt.Num() >= 3 && Hurt[0] > Hurt[1] && Hurt[1] > Hurt[2]);
	return true;
}

KAIJU_WORLD_TEST(FKaijuStrikeBuildingTest, "StrikeBuilding")

bool FKaijuStrikeBuildingTest::RunTest(const FString&)
{
	FArena Arena;
	if (!Arena.Start(*this)) { return false; }
	ADestructibleBuilding* Weak = Put(Arena, EBuildingClass::Weak, FVector(38, 0, 0));
	ADestructibleBuilding* Behind = Put(Arena, EBuildingClass::Medium, FVector(-60, 0, 0));
	AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem);
	Golem->GetMonsterMovement()->Press(EStrikeClass::Heavy);
	Arena.Run(1.2);
	TestTrue(TEXT("A miss still brings down what is there"), Weak->GetState() == EBuildingState::Falling);
	TestTrue(TEXT("But nothing behind him"), Behind->GetHealth() == 260.0);
	TestTrue(TEXT("It falls away from him"), Weak->GetFall().Direction.X > 0.9);
	Arena.Run(4.0);
	TestTrue(TEXT("And leaves rubble"), Weak->GetState() == EBuildingState::Rubble && City(Arena).GetPiles().Num() >= 2);

	// He walks over what is left.
	Arena.Run(6.0, [&] { Golem->AddMovementInput(FVector::ForwardVector); });
	const double High = Golem->GetFeet().Z / Kaiju::Metre;
	TestTrue(FString::Printf(TEXT("He crosses the rubble (at %.0f m)"), Golem->GetFeet().X / Kaiju::Metre), Golem->GetFeet().X > 60.0 * Kaiju::Metre);
	TestTrue(TEXT("And is on the ground or on a pile"), High > -0.5 && High < 8.0);
	return true;
}

KAIJU_WORLD_TEST(FKaijuCrushTest, "Crush")

bool FKaijuCrushTest::RunTest(const FString&)
{
	// He walks under the building he hit himself.
	FArena Arena;
	if (!Arena.Start(*this)) { return false; }
	ADestructibleBuilding* Block = Put(Arena, EBuildingClass::Medium, FVector(-60, 0, 0));
	AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem);
	AMonsterCharacter* Fenrir = Arena.Add(EMonsterKind::Fenrir, FVector(0, 80, 0));
	City(Arena).Hit(*Block, Blow(FVector2D(1, 0), 1000.0));
	TestTrue(TEXT("It warns first"), Block->GetFall().IsWarning());
	Arena.Run(0.9);
	TestTrue(TEXT("Nobody is hurt while it warns"), Golem->GetHealth() == 4800.0);
	const double Takes = Arena.TimeUntil([&] { return Golem->GetHealth() < 4800.0; }, [] {});
	TestEqual(TEXT("175 for a medium building"), 4800.0 - Golem->GetHealth(), 175.0);
	TestTrue(TEXT("There was time to get away"), Takes + 0.9 > 1.8);
	TestTrue(TEXT("It pins him"), Golem->GetMonsterMovement()->GetFight().State == EMonsterState::Pinned);
	const double Slow = Arena.TimeUntil([&] { return Golem->GetMonsterMovement()->GetFight().State != EMonsterState::Pinned; }, [] {});
	TestEqual(TEXT("For a second and a half"), Slow, 1.5, 0.05);
	TestEqual(TEXT("Only once"), 4800.0 - Golem->GetHealth(), 175.0);
	TestEqual(TEXT("Who stood beside it is fine"), Fenrir->GetHealth(), 3200.0);
	Arena.Run(3.0);
	TestTrue(TEXT("He stands up again"), Golem->GetMonsterMovement()->GetFight().State == EMonsterState::Free);
	TestTrue(TEXT("On top of the rubble, not in it"), Golem->GetFeet().Z > -10.0);

	// Pressing buttons gets her out sooner.
	ADestructibleBuilding* Other = Put(Arena, EBuildingClass::Weak, FVector(0, 50, 0), 40.0, FVector2D(44, 20));
	City(Arena).Hit(*Other, Blow(FVector2D(0, 1), 1000.0));
	const auto State = [&] { return Fenrir->GetMonsterMovement()->GetFight().State; };
	Arena.TimeUntil([&] { return State() == EMonsterState::Pinned; }, [] {});
	int32 Step = 0;
	const double Quick = Arena.TimeUntil([&] { return State() != EMonsterState::Pinned; }, [&]
	{
		if (++Step % 8 == 0) { Fenrir->GetMonsterMovement()->Press(EStrikeClass::Light); }
	});
	AddInfo(FString::Printf(TEXT("Pinned %.2f s, mashing %.2f s"), Slow, Quick));
	TestTrue(TEXT("Mashing helps"), Quick < 0.9);
	return true;
}

KAIJU_WORLD_TEST(FKaijuMeetTest, "FallingAgainst")

bool FKaijuMeetTest::RunTest(const FString&)
{
	const FVector2D Ahead(1, 0);
	{
		FArena Arena;
		if (!Arena.Start(*this)) { return false; }
		ADestructibleBuilding* Tall = Put(Arena, EBuildingClass::Medium, FVector(0, 0, 0));
		ADestructibleBuilding* Low = Put(Arena, EBuildingClass::Weak, FVector(60, 0, 0));
		City(Arena).Hit(*Tall, Blow(Ahead, 1000.0));
		Arena.Run(8.0);
		TestTrue(TEXT("A weaker building is knocked over"), Tall->GetState() == EBuildingState::Rubble && Low->GetState() == EBuildingState::Rubble);
	}
	{
		FArena Arena;
		if (!Arena.Start(*this)) { return false; }
		ADestructibleBuilding* Hit = Put(Arena, EBuildingClass::Medium, FVector(0, 0, 0));
		ADestructibleBuilding* Equal = Put(Arena, EBuildingClass::Medium, FVector(64, 0, 0));
		City(Arena).Hit(*Hit, Blow(Ahead, 1000.0));
		Arena.Run(6.0);
		TestTrue(TEXT("An equal one holds it at a lean"), Hit->GetState() == EBuildingState::Leaning);
		TestTrue(TEXT("And is damaged by it"), Equal->GetState() == EBuildingState::Damaged);
		City(Arena).Hit(*Hit, Blow(Ahead, 10.0));
		Arena.Run(8.0);
		TestTrue(TEXT("The next blow brings both down"), Hit->GetState() == EBuildingState::Rubble && Equal->GetState() == EBuildingState::Rubble);
	}
	{
		FArena Arena;
		if (!Arena.Start(*this)) { return false; }
		ADestructibleBuilding* Hit = Put(Arena, EBuildingClass::Medium, FVector(0, 0, 0));
		ADestructibleBuilding* Tower = Put(Arena, EBuildingClass::Strong, FVector(68, 0, 0));
		City(Arena).Hit(*Hit, Blow(Ahead, 1000.0));
		Arena.Run(6.0);
		TestTrue(TEXT("A stronger one stops it"), Hit->GetState() == EBuildingState::Rubble && Tower->IsStanding() && Tower->GetHealth() < 700.0);
	}
	{
		FArena Arena;
		if (!Arena.Start(*this)) { return false; }
		TArray<ADestructibleBuilding*> Row;
		for (int32 I = 0; I < 5; ++I)
		{
			Row.Add(Put(Arena, EBuildingClass::Weak, FVector(I * 42.0, 0, 0)));
			if (I > 0) { City(Arena).Hit(*Row[I], Blow(Ahead, 40.0)); }
		}
		City(Arena).Hit(*Row[0], Blow(Ahead, 1000.0));
		Arena.Run(12.0);
		int32 Down = 0;
		for (const ADestructibleBuilding* One : Row) { Down += One->GetState() == EBuildingState::Rubble; }
		TestEqual(TEXT("A chain ends after three"), Down, 3);
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuSameFallTest, "SameFall")

bool FKaijuSameFallTest::RunTest(const FString&)
{
	// The same hit gives the same street, whatever the frame rate; a light and a hard one don't.
	const auto Wreck = [this](float Dt, double Push, const FVector2D& Way, FVector2D& Fell, double& Time)
	{
		FArena Arena;
		if (!Arena.Start(*this)) { return FString(); }
		ADestructibleBuilding* Tower = Put(Arena, EBuildingClass::Strong, FVector(0, 0, 0));
		City(Arena).Hit(*Tower, Blow(Way, 1000.0, Push));
		for (Time = 0.0; Tower->GetState() != EBuildingState::Rubble && Time < 12.0; Time += Dt) { Arena.Wrapper.TickTestWorld(Dt); }
		Fell = Tower->GetFall().Direction;
		FString Out;
		for (const ARubblePile* Pile : City(Arena).GetPiles()) { Out += Pile->GetActorLocation().ToCompactString() + Pile->GetActorRotation().ToCompactString(); }
		return Out;
	};
	FVector2D WayA, WayB, WayC;
	double TimeA, TimeB, TimeC;
	const FString A = Wreck(1.f / 60.f, 14.0, FVector2D(1, 0), WayA, TimeA), B = Wreck(1.f / 25.f, 14.0, FVector2D(1, 0), WayB, TimeB);
	Wreck(1.f / 60.f, 105.0, FVector2D(0.6, 0.8), WayC, TimeC);
	AddInfo(FString::Printf(TEXT("Tower down after %.1f s, or %.1f s when hit hard"), TimeA, TimeC));
	TestTrue(TEXT("The same rubble at 60 and at 25 frames per second"), A == B && !A.IsEmpty());
	TestTrue(TEXT("A hard hit is faster and goes another way"), TimeC < TimeA - 0.4 && !WayC.Equals(WayA, 0.1));
	return true;
}

KAIJU_WORLD_TEST(FKaijuWadeTest, "WadeThrough")

bool FKaijuWadeTest::RunTest(const FString&)
{
	FArena Arena;
	if (!Arena.Start(*this)) { return false; }
	ADestructibleBuilding* Weak = Put(Arena, EBuildingClass::Weak, FVector(90, 0, 0));
	ADestructibleBuilding* Medium = Put(Arena, EBuildingClass::Medium, FVector(220, 0, 0));
	AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem);
	Golem->GetMonsterMovement()->SetSprint(true);
	double Slowest = 100.0;
	Arena.Run(12.0, [&]
	{
		Golem->AddMovementInput(FVector::ForwardVector);
		const double X = Golem->GetFeet().X / Kaiju::Metre;
		if (X > 70.0 && X < 110.0) { Slowest = FMath::Min(Slowest, Speed(Golem)); }
	});
	AddInfo(FString::Printf(TEXT("Golem runs through a weak building at %.0f m/s and stops at %.0f m"), Slowest, Golem->GetFeet().X / Kaiju::Metre));
	TestTrue(TEXT("A weak building doesn't stop him"), !Weak->IsStanding() && Slowest > 15.0);
	TestTrue(TEXT("A medium one does"), Medium->IsStanding() && Golem->GetFeet().X < 200.0 * Kaiju::Metre);
	TestEqual(TEXT("Running into them doesn't hurt"), Golem->GetHealth(), 4800.0);
	return true;
}

KAIJU_WORLD_TEST(FKaijuShipTest, "Ship")

bool FKaijuShipTest::RunTest(const FString&)
{
	FArena Arena;
	if (!Arena.Start(*this)) { return false; }
	AMooredShip* Ship = Arena.Wrapper.GetTestWorld()->SpawnActorDeferred<AMooredShip>(AMooredShip::StaticClass(), FTransform(FVector(0, 60, 0) * Kaiju::Metre));
	Ship->Walls = { FBox(FVector(-80, -15, -6), FVector(60, 15, 25)), FBox(FVector(60, -5, -6), FVector(85, 5, 13)) };
	Ship->FinishSpawning(FTransform(FVector(0, 60, 0) * Kaiju::Metre));
	TestTrue(TEXT("Its bow is narrow"), Ship->Nearest(FVector2D(75, 50)).Equals(FVector2D(75, 55), 0.01));

	AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem);
	Arena.Run(5.0, [&] { Golem->AddMovementInput(FVector::RightVector); });
	const double Stops = Golem->GetFeet().Y / Kaiju::Metre;
	TestTrue(FString::Printf(TEXT("Nobody walks through it (%.0f m)"), Stops), Stops > 20.0 && Stops < 45.0);
	TestEqual(TEXT("Leaning on it doesn't move it"), Ship->GetHeel(), 0.0);

	double Most = 0.0, Back = 0.0;
	Golem->GetMonsterMovement()->PressMove(EMonsterMove::Heavy);
	Arena.Run(8.0, [&] { Most = FMath::Max(Most, Ship->GetHeel()); Back = FMath::Min(Back, Ship->GetHeel()); });
	AddInfo(FString::Printf(TEXT("A punch heels it over by %.1f degrees, and it swings back by %.1f"), Most, -Back));
	TestTrue(TEXT("A blow heels it over, away from him"), Most > 0.7 && Most < 8.0);
	TestTrue(TEXT("And it swings back, less far"), Back < -0.1 && -Back < Most);
	Arena.Run(30.0);
	TestEqual(TEXT("Until it is calm"), Ship->GetHeel(), 0.0, 0.02);

	const double Before = Golem->GetHealth();
	Throw(Golem, FVector(0, 60, 10));
	Most = 0.0;
	Arena.Run(3.0, [&] { Most = FMath::Max(Most, Ship->GetHeel()); });
	TestTrue(TEXT("Being thrown into it hurts, and it feels that too"), Golem->GetHealth() < Before && Most > 0.7);
	return true;
}

KAIJU_WORLD_TEST(FKaijuWaterTest, "Water")

bool FKaijuWaterTest::RunTest(const FString&)
{
	FArena Arena;
	if (!Arena.Start(*this)) { return false; }
	UKaijuEffects& Effects = *Arena.Wrapper.GetTestWorld()->GetSubsystem<UKaijuEffects>();
	const UKaijuSpray& Spray = *Arena.Wrapper.GetTestWorld()->GetSubsystem<UKaijuSpray>();
	const FDustBurst Dust = FDustBurst::Make(10, 5.f, 3.f, 4.f, 10.f, 3.f, 2.f, 0.5f, 5, 0.5f, 10.f);
	const double Water = City(Arena).GetData().WaterLevel;
	Effects.Burst(Dust, FVector(0, 0, Water + 2.0), 1.0);
	TestTrue(TEXT("The street raises dust"), Effects.CountPuffs() == 10 && Spray.Count() == 0);
	Effects.Burst(Dust, FVector(0, 0, Water - 2.0), 1.0);
	TestTrue(TEXT("The bed of the harbour throws up water instead"), Effects.CountPuffs() == 10 && Spray.Count() > 5);
	Arena.Run(12.0);
	TestEqual(TEXT("Which falls back, and its foam goes"), Spray.Count(), 0);
	return true;
}

#endif
