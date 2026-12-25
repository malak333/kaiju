#include "Tests/Arena.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "Rules/HitRules.h"
#include "Rules/MonsterRoster.h"

using namespace KaijuTest;

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FKaijuResolveTest, "Kaiju.Rules.Resolve", EAutomationTestFlags_ApplicationContextMask | EAutomationTestFlags::ProductFilter)

bool FKaijuResolveTest::RunTest(const FString&)
{
	const FMonsterFightStats GolemStats = KaijuRoster::GolemFight(), FenrirStats = KaijuRoster::FenrirFight();
	FFighter Golem, Fenrir;
	Golem.Mass = 3.0;
	Golem.Attack = Fenrir.Attack = EStrikeClass::Heavy;
	const FVector2D Ahead(1.0, 0.0);

	const FStrikeOutcome Swing = KaijuRules::ResolveStrike(Golem, Fenrir, GolemStats.Heavy[0], 35.0, Ahead);
	TestEqual(TEXT("Golem's heavy does 140"), Swing.Damage, 140.0);
	TestTrue(TEXT("and launches her"), Swing.Reaction == EHitReaction::Launch);
	TestEqual(TEXT("at about 60 m/s"), Swing.Velocity.Size(), 60.62, 0.05);

	const FStrikeOutcome Check = KaijuRules::ResolveStrike(Fenrir, Golem, FenrirStats.Heavy[0], 35.0, Ahead);
	TestTrue(TEXT("Fenrir's first-gear heavy only shoves him"), Check.Reaction == EHitReaction::Shove && Check.Velocity.Z == 0.0);
	TestEqual(TEXT("at about 20 m/s"), Check.Velocity.Size(), 20.21, 0.05);
	Fenrir.Gear = 3;
	const FStrikeOutcome Ram = KaijuRules::ResolveStrike(Fenrir, Golem, FenrirStats.Heavy[0], 62.0, Ahead);
	TestTrue(TEXT("In third gear she launches even him"), Ram.Reaction == EHitReaction::Launch && Ram.Damage == 110.0);
	Fenrir.Gear = 0;

	FFighter Bite = Fenrir;
	Bite.Attack = EStrikeClass::Light;
	FFighter Swinging = Golem;
	Swinging.State = EMonsterState::Attacking;
	Swinging.bCommitted = true;
	const FStrikeOutcome Shrugged = KaijuRules::ResolveStrike(Bite, Swinging, FenrirStats.Light[0], 0.0, Ahead);
	TestTrue(TEXT("A heavy pushes through bites but still feels them"), Shrugged.Reaction == EHitReaction::None && Shrugged.Damage == 25.0);
	Swinging.Attack = EStrikeClass::Light;
	TestTrue(TEXT("Bites can't lock his jabs either"), KaijuRules::ResolveStrike(Bite, Swinging, FenrirStats.Light[0], 0.0, Ahead).Reaction == EHitReaction::None);
	TestTrue(TEXT("Bites do make him flinch when he stands idle"), KaijuRules::ResolveStrike(Bite, Golem, FenrirStats.Light[0], 0.0, Ahead).Reaction == EHitReaction::Flinch);

	FFighter Flying = Fenrir;
	Flying.State = EMonsterState::Launched;
	const FStrikeOutcome Juggle = KaijuRules::ResolveStrike(Golem, Flying, GolemStats.Heavy[0], 35.0, Ahead);
	TestTrue(TEXT("Nobody is juggled"), Juggle.Reaction == EHitReaction::None && Juggle.Damage == 140.0);
	FFighter Risen = Fenrir;
	Risen.bSafe = true;
	const FStrikeOutcome Pushed = KaijuRules::ResolveStrike(Golem, Risen, GolemStats.Heavy[0], 35.0, Ahead);
	TestTrue(TEXT("Someone just up is pushed, not launched"), Pushed.Reaction == EHitReaction::Shove && Pushed.Velocity.Size() <= 10.01);

	TestTrue(TEXT("Reaches straight ahead"), KaijuRules::Reaches(GolemStats.Heavy[0], FVector2D(38, 0), 0.0, 7.0));
	TestFalse(TEXT("Not too far"), KaijuRules::Reaches(GolemStats.Heavy[0], FVector2D(45, 0), 0.0, 7.0));
	TestFalse(TEXT("Not behind him"), KaijuRules::Reaches(GolemStats.Heavy[0], FVector2D(-30, 0), 0.0, 7.0));
	// She stands beside him, he faces her chest.
	TestTrue(TEXT("A long body is hit at any part"), KaijuRules::ReachesBody(GolemStats.Light[0], FVector2D(20, -12), FVector2D(20, 27), 66.0, 7.0));
	TestFalse(TEXT("But not past its end"), KaijuRules::ReachesBody(GolemStats.Light[0], FVector2D(20, -12), FVector2D(20, 27), 170.0, 7.0));
	return true;
}

KAIJU_WORLD_TEST(FKaijuLaunchFlightTest, "Launch")

bool FKaijuLaunchFlightTest::RunTest(const FString&)
{
	FArena Arena;
	if (!Arena.Start(*this)) { return false; }
	AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem);
	AMonsterCharacter* Fenrir = Arena.Add(EMonsterKind::Fenrir, FVector(32, 0, 0));
	UMonsterMovementComponent* Attack = Golem->GetMonsterMovement();
	UMonsterMovementComponent* Victim = Fenrir->GetMonsterMovement();

	Attack->Press(EStrikeClass::Heavy);
	TestTrue(TEXT("Reacts on the press itself"), Attack->GetFight().State == EMonsterState::Attacking);
	const double Contact = Arena.TimeUntil([&] { return Fenrir->GetHealth() < 3200.0; }, [] {});
	TestEqual(TEXT("Lands after the wind-up"), Contact, 0.9, 0.035);
	TestEqual(TEXT("140 damage"), 3200.0 - Fenrir->GetHealth(), 140.0);

	const FVector From = Fenrir->GetFeet(), GolemAt = Golem->GetFeet();
	const double Frozen = Arena.TimeUntil([&] { return !Fenrir->GetFeet().Equals(From, 1.0); }, [] {});
	TestEqual(TEXT("Both freeze on impact"), Frozen, (double)KaijuRules::HitPause(140.f), 0.035);
	TestTrue(TEXT("Golem froze too"), Golem->GetFeet().Equals(GolemAt, 5.0));
	TestEqual(TEXT("Leaves at about 60 m/s"), Fenrir->GetVelocity().Size() / Kaiju::Metre, 60.6, 1.0);

	double Highest = 0.0;
	const double Down = Arena.TimeUntil([&] { return Victim->GetFight().bTouchedDown; }, [&] { Highest = FMath::Max(Highest, Fenrir->GetFeet().Z / Kaiju::Metre); });
	const double Flight = FVector::Dist2D(Fenrir->GetFeet(), From) / Kaiju::Metre;
	const double Free = Arena.TimeUntil([&] { return Victim->GetFight().State == EMonsterState::Free; }, [] {});
	const double Total = FVector::Dist2D(Fenrir->GetFeet(), From) / Kaiju::Metre;
	AddInfo(FString::Printf(TEXT("Golem launches Fenrir: %.0f m through the air in %.2f s, %.0f m high, %.0f m in all, back in control after %.1f s"), Flight, Down, Highest, Total, Down + Free));
	TestTrue(TEXT("Flies about a block"), Flight > 90.0 && Flight < 120.0);
	TestTrue(TEXT("Back in the fight soon"), Down + Free < 4.0);
	return true;
}

KAIJU_WORLD_TEST(FKaijuShoveTest, "Shove")

bool FKaijuShoveTest::RunTest(const FString&)
{
	FArena Arena;
	if (!Arena.Start(*this)) { return false; }
	AMonsterCharacter* Fenrir = Arena.Add(EMonsterKind::Fenrir);
	AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem, FVector(32, 0, 0));
	// Face to face: his back is weak.
	Golem->GetMonsterMovement()->SetHeading(180.0);
	const FVector From = Golem->GetFeet();
	bool bFlew = false;
	Fenrir->GetMonsterMovement()->Press(EStrikeClass::Heavy);
	Arena.Run(3.0, [&] { bFlew |= Golem->GetMonsterMovement()->IsFalling(); });
	const double Moved = FVector::Dist2D(Golem->GetFeet(), From) / Kaiju::Metre;
	AddInfo(FString::Printf(TEXT("Fenrir's standing heavy moves Golem %.1f m"), Moved));
	TestEqual(TEXT("60 damage"), 4800.0 - Golem->GetHealth(), 60.0);
	TestFalse(TEXT("Never leaves the ground"), bFlew);
	TestTrue(TEXT("Barely shifts him"), Moved > 0.5 && Moved < 8.0);
	return true;
}

KAIJU_WORLD_TEST(FKaijuTradeTest, "Trade")

bool FKaijuTradeTest::RunTest(const FString&)
{
	// The same trade with either one spawned first has to end the same way.
	double Flown[2][2] = {};
	for (int32 Order = 0; Order < 2; ++Order)
	{
		FArena Arena;
		if (!Arena.Start(*this)) { return false; }
		AMonsterCharacter* Left = nullptr;
		AMonsterCharacter* Right = nullptr;
		for (int32 I = 0; I < 2; ++I)
		{
			const bool bLeft = (I == 0) == (Order == 0);
			AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem, FVector(bLeft ? 0 : 34, 0, 0));
			Golem->GetMonsterMovement()->SetHeading(bLeft ? 0.0 : 180.0);
			(bLeft ? Left : Right) = Golem;
		}
		const FVector LeftFrom = Left->GetFeet(), RightFrom = Right->GetFeet();
		Left->GetMonsterMovement()->Press(EStrikeClass::Heavy);
		Right->GetMonsterMovement()->Press(EStrikeClass::Heavy);
		Arena.Run(5.0);
		TestTrue(TEXT("Both are hurt"), Left->GetHealth() == 4660.0 && Right->GetHealth() == 4660.0);
		Flown[Order][0] = FVector::Dist2D(Left->GetFeet(), LeftFrom);
		Flown[Order][1] = FVector::Dist2D(Right->GetFeet(), RightFrom);
	}
	TestTrue(TEXT("Both fly"), Flown[0][0] > 1000.0);
	TestEqual(TEXT("Equally far"), Flown[0][0], Flown[0][1], 20.0);
	TestEqual(TEXT("Whoever spawned first"), Flown[0][0], Flown[1][0], 20.0);
	return true;
}

KAIJU_WORLD_TEST(FKaijuChainTest, "Chain")

bool FKaijuChainTest::RunTest(const FString&)
{
	FArena Arena;
	if (!Arena.Start(*this)) { return false; }
	AMonsterCharacter* Fenrir = Arena.Add(EMonsterKind::Fenrir);
	AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem, FVector(32, 0, 0));
	UMonsterMovementComponent* Bites = Fenrir->GetMonsterMovement();
	double Mashed = 0.0;
	int32 Furthest = 0;
	Arena.Run(1.35, [&]
	{
		Mashed += FArena::Step;
		if (Mashed >= 0.1) { Mashed = 0.0; Bites->Press(EStrikeClass::Light); }
		Furthest = FMath::Max(Furthest, Bites->GetFight().StrikeIndex);
	});
	TestEqual(TEXT("Mashing reaches the third bite"), Furthest, 2);
	TestEqual(TEXT("Each bite counts once"), 4800.0 - Golem->GetHealth(), 75.0);

	FArena Second;
	if (!Second.Start(*this)) { return false; }
	AMonsterCharacter* Biter = Second.Add(EMonsterKind::Fenrir);
	AMonsterCharacter* Swinger = Second.Add(EMonsterKind::Golem, FVector(32, 0, 0));
	Swinger->GetMonsterMovement()->SetHeading(180.0);
	Swinger->GetMonsterMovement()->Press(EStrikeClass::Heavy);
	Second.Run(1.3, [&] { Biter->GetMonsterMovement()->Press(EStrikeClass::Light); });
	TestTrue(TEXT("He is bitten during the wind-up"), Swinger->GetHealth() < 4800.0);
	TestTrue(TEXT("and his swing lands anyway"), Biter->GetMonsterMovement()->GetFight().State == EMonsterState::Launched);
	return true;
}

KAIJU_WORLD_TEST(FKaijuMissTest, "Miss")

bool FKaijuMissTest::RunTest(const FString&)
{
	FArena Arena;
	if (!Arena.Start(*this)) { return false; }
	AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem);
	const auto AddCar = [&](double X)
	{
		AActor* Actor = Arena.Wrapper.GetTestWorld()->SpawnActor<AActor>();
		UBoxComponent* Car = NewObject<UBoxComponent>(Actor);
		Car->SetBoxExtent(FVector(225, 90, 75));
		Car->SetCollisionProfileName(TEXT("Prop"));
		Actor->SetRootComponent(Car);
		Car->SetWorldLocation(FVector(X * Kaiju::Metre, 0, 76));
		Car->RegisterComponent();
		Car->SetSimulatePhysics(true);
		Car->SetMassOverrideInKg(NAME_None, 1500.f);
		return Car;
	};
	const UBoxComponent* Near = AddCar(30.0);
	const UBoxComponent* Far = AddCar(200.0);
	Arena.Run(0.5);
	const double Rest = Near->GetComponentLocation().Z, FarRest = Far->GetComponentLocation().Z;

	Golem->GetMonsterMovement()->Press(EStrikeClass::Heavy);
	double Top = 0.0, FarTop = 0.0;
	const double Busy = Arena.TimeUntil([&] { return Golem->GetMonsterMovement()->GetFight().State == EMonsterState::Free; }, [&]
	{
		Top = FMath::Max(Top, Near->GetComponentLocation().Z - Rest);
		FarTop = FMath::Max(FarTop, Far->GetComponentLocation().Z - FarRest);
	});
	AddInfo(FString::Printf(TEXT("A missed heavy throws a car %.1f m up"), Top / Kaiju::Metre));
	TestEqual(TEXT("A miss costs the whole swing and no pause"), Busy, 1.8, 0.035);
	TestTrue(TEXT("Nearby cars jump"), Top > 100.0);
	TestTrue(TEXT("Distant ones don't"), FarTop < 10.0);
	return true;
}

KAIJU_WORLD_TEST(FKaijuCrashWorldTest, "Crash")

bool FKaijuCrashWorldTest::RunTest(const FString&)
{
	FArena Arena;
	if (!Arena.Start(*this)) { return false; }
	Arena.AddBox(FVector(110, 0, 100), FVector(20, 400, 200), ECC_Building);
	AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem);
	AMonsterCharacter* Fenrir = Arena.Add(EMonsterKind::Fenrir, FVector(32, 0, 0));
	Golem->GetMonsterMovement()->Press(EStrikeClass::Heavy);
	Arena.Run(5.0);
	const double Crash = 3200.0 - Fenrir->GetHealth() - 140.0;
	AddInfo(FString::Printf(TEXT("Crashing into a tower costs her %.0f"), Crash));
	TestEqual(TEXT("56 m/s straight into the wall, once"), Crash, (double)KaijuRules::CrashDamage(56.2f), 2.0);
	TestTrue(TEXT("The wall stops her"), Fenrir->GetFeet().X < 100.0 * Kaiju::Metre);
	TestTrue(TEXT("and she gets up"), Fenrir->GetMonsterMovement()->GetFight().State == EMonsterState::Free);

	// The end of the arena is a wall too, only that nobody sees it.
	FArena Sea;
	if (!Sea.Start(*this)) { return false; }
	Sea.AddBox(FVector(110, 0, 100), FVector(20, 400, 200), ECC_Building)->SetActorHiddenInGame(true);
	Golem = Sea.Add(EMonsterKind::Golem);
	Fenrir = Sea.Add(EMonsterKind::Fenrir, FVector(32, 0, 0));
	Golem->GetMonsterMovement()->Press(EStrikeClass::Heavy);
	Sea.Run(5.0);
	TestEqual(TEXT("Nobody crashes into what can't be seen"), 3200.0 - Fenrir->GetHealth(), 140.0, 0.01);
	TestTrue(TEXT("It stops her all the same"), Fenrir->GetFeet().X < 100.0 * Kaiju::Metre);
	TestTrue(TEXT("and she gets up here too"), Fenrir->GetMonsterMovement()->GetFight().State == EMonsterState::Free);
	return true;
}

KAIJU_WORLD_TEST(FKaijuDoubleTapTest, "DoubleTap")

bool FKaijuDoubleTapTest::RunTest(const FString&)
{
	for (int32 Taps = 1; Taps <= 2; ++Taps)
	{
		FArena Arena;
		if (!Arena.Start(*this)) { return false; }
		AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem);
		UMonsterMovementComponent* Movement = Golem->GetMonsterMovement();
		Movement->Press(EStrikeClass::Light);
		Arena.Run(0.2);
		if (Taps == 2) { Movement->Press(EStrikeClass::Light); }
		int32 Furthest = 0;
		Arena.Run(2.0, [&] { Furthest = FMath::Max(Furthest, Movement->GetFight().StrikeIndex); });
		TestEqual(FString::Printf(TEXT("%d quick taps give that many punches"), Taps), Furthest + 1, Taps);
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuPunishTest, "Punish")

bool FKaijuPunishTest::RunTest(const FString&)
{
	double Open[2] = {};
	for (int32 Bitten = 0; Bitten < 2; ++Bitten)
	{
		FArena Arena;
		if (!Arena.Start(*this)) { return false; }
		// She stands behind him, so his swing misses.
		AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem);
		AMonsterCharacter* Fenrir = Arena.Add(EMonsterKind::Fenrir, FVector(-34, 0, 0));
		Golem->GetMonsterMovement()->Press(EStrikeClass::Heavy);
		Arena.Run(1.05);
		if (Bitten) { Fenrir->GetMonsterMovement()->Press(EStrikeClass::Light); }
		Open[Bitten] = Arena.TimeUntil([&] { return Golem->GetMonsterMovement()->GetFight().State == EMonsterState::Free; }, [] {});
		TestEqual(TEXT("Bitten or not"), Golem->GetHealth() < 4800.0, Bitten == 1);
	}
	TestTrue(TEXT("Biting him after a miss never frees him sooner"), Open[1] >= Open[0] - 0.02);
	return true;
}

KAIJU_WORLD_TEST(FKaijuSwapTest, "SwapInFlight")

bool FKaijuSwapTest::RunTest(const FString&)
{
	// What the engine does to a monster when somebody takes it over: at rest in the hit pause, and just off the ground.
	for (const double After : { 0.0, 0.05, 0.3 })
	{
		FArena Arena;
		if (!Arena.Start(*this)) { return false; }
		AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem);
		AMonsterCharacter* Fenrir = Arena.Add(EMonsterKind::Fenrir, FVector(32, 0, 0));
		Golem->GetMonsterMovement()->Press(EStrikeClass::Heavy);
		Arena.TimeUntil([&] { return Fenrir->GetHealth() < 3200.0; }, [] {});
		const FVector From = Fenrir->GetFeet();
		Arena.Run(After);
		Fenrir->GetMonsterMovement()->StopMovementImmediately();
		Fenrir->Restart();
		Arena.Run(5.0);
		TestTrue(TEXT("Still flies the whole way"), FVector::Dist2D(Fenrir->GetFeet(), From) > 90.0 * Kaiju::Metre);
		TestTrue(TEXT("and gets back up"), Fenrir->GetMonsterMovement()->GetFight().State == EMonsterState::Free);
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuRamTest, "Ram")

bool FKaijuRamTest::RunTest(const FString&)
{
	FArena Arena;
	if (!Arena.Start(*this)) { return false; }
	AMonsterCharacter* Fenrir = Arena.Add(EMonsterKind::Fenrir);
	AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem, FVector(230, 0, 0));
	UMonsterMovementComponent* Movement = Fenrir->GetMonsterMovement();
	Movement->SetSprint(true);
	const FVector From = Golem->GetFeet();
	bool bFlew = false;
	Arena.Run(8.0, [&]
	{
		if (Golem->GetHealth() == 4800.0)
		{
			Fenrir->AddMovementInput(FVector::ForwardVector);
			if (FVector::Dist2D(Golem->GetFeet(), Fenrir->GetFeet()) < 65.0 * Kaiju::Metre && Movement->GetFight().State == EMonsterState::Free)
			{
				Movement->Press(EStrikeClass::Heavy);
			}
		}
		bFlew |= Golem->GetMonsterMovement()->IsFalling();
	});
	AddInfo(FString::Printf(TEXT("A third-gear ram moves Golem %.0f m"), FVector::Dist2D(Golem->GetFeet(), From) / Kaiju::Metre));
	TestEqual(TEXT("Third gear does 110"), 4800.0 - Golem->GetHealth(), 110.0);
	TestTrue(TEXT("and lifts even Golem off his feet"), bFlew);
	return true;
}

KAIJU_WORLD_TEST(FKaijuHitchTest, "Hitch")

bool FKaijuHitchTest::RunTest(const FString&)
{
	for (int32 Taps = 1; Taps <= 2; ++Taps)
	{
		FArena Arena;
		if (!Arena.Start(*this)) { return false; }
		AMonsterCharacter* Fenrir = Arena.Add(EMonsterKind::Fenrir);
		AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem, FVector(32, 0, 0));
		for (int32 I = 0; I < Taps; ++I) { Fenrir->GetMonsterMovement()->Press(EStrikeClass::Light); }
		// One frame long enough to swallow a whole bite.
		Arena.Wrapper.TickTestWorld(0.42f);
		Arena.Run(1.5);
		TestEqual(FString::Printf(TEXT("%d bites through a long frame all count once"), Taps), 4800.0 - Golem->GetHealth(), 25.0 * Taps);
	}
	return true;
}

#endif
