#include "Tests/CityArena.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "City/RubblePile.h"
#include "Combat/KaijuCombatSubsystem.h"
#include "Components/CapsuleComponent.h"
#include "Rules/HitRules.h"
#include "Rules/MonsterRoster.h"

using namespace KaijuTest;

namespace
{
	/** Both monsters on one line, facing each other, with everything that was said about their moves. */
	struct FDuel
	{
		FArena Arena;
		AMonsterCharacter* Golem = nullptr;
		AMonsterCharacter* Fenrir = nullptr;
		TArray<TTuple<const AMonsterCharacter*, EMonsterMove, EMoveNews>> Said;

		bool Start(FAutomationTestBase& Test, const FVector& GolemAt, const FVector& FenrirAt)
		{
			if (!Arena.Start(Test))
			{
				return false;
			}
			Golem = Arena.Add(EMonsterKind::Golem, GolemAt);
			Fenrir = Arena.Add(EMonsterKind::Fenrir, FenrirAt);
			Face(Golem, FenrirAt - GolemAt);
			Face(Fenrir, GolemAt - FenrirAt);
			Arena.Wrapper.GetTestWorld()->GetSubsystem<UKaijuCombatSubsystem>()->OnMove.AddLambda([this](const AMonsterCharacter& Who, EMonsterMove Move, EMoveNews What) { Said.Emplace(&Who, Move, What); });
			return true;
		}

		static void Face(AMonsterCharacter* Monster, const FVector& Way) { Monster->GetMonsterMovement()->SetHeading(Way.Rotation().Yaw); }

		int32 Heard(const AMonsterCharacter* Who, EMoveNews What) const
		{
			return Said.FilterByPredicate([&](const auto& One) { return One.template Get<0>() == Who && One.template Get<2>() == What; }).Num();
		}

		/** She sprints along her heading until she has third gear. */
		double RunUp()
		{
			UMonsterMovementComponent* Legs = Fenrir->GetMonsterMovement();
			Legs->SetSprint(true);
			return Arena.TimeUntil([&] { return Legs->GetMoveState().Gear == 3 && Speed(Fenrir) > 60.0; }, [&] { Run(Fenrir); });
		}

		static void Run(AMonsterCharacter* Monster) { Monster->AddMovementInput(FRotator(0.0, Monster->GetMonsterMovement()->GetMoveState().Yaw, 0.0).Vector()); }
		double Between() const { return FVector::Dist2D(Golem->GetFeet(), Fenrir->GetFeet()) / Kaiju::Metre; }
	};

	EMonsterState StateOf(const AMonsterCharacter* Monster) { return Monster->GetMonsterMovement()->GetFight().State; }
	void PressMove(AMonsterCharacter* Monster, EMonsterMove Move) { Monster->GetMonsterMovement()->PressMove(Move); }
	void ReleaseMove(AMonsterCharacter* Monster, EMonsterMove Move) { Monster->GetMonsterMovement()->ReleaseMove(Move); }
	void Tap(AMonsterCharacter* Monster, EMonsterMove Move) { PressMove(Monster, Move); ReleaseMove(Monster, Move); }
	FVector2D Flat(const AMonsterCharacter* Monster) { return FVector2D(Monster->GetFeet()) / Kaiju::Metre; }
}

KAIJU_WORLD_TEST(FKaijuBraceTest, "Move.Brace")

bool FKaijuBraceTest::RunTest(const FString&)
{
	// The same third-gear ram, into his front, his braced front and his braced back.
	enum { Open, Front, Behind };
	for (const int32 How : { Open, Front, Behind })
	{
		FDuel Duel;
		if (!Duel.Start(*this, FVector::ZeroVector, FVector(230, 0, 0))) { return false; }
		if (How == Behind) { Duel.Golem->GetMonsterMovement()->SetHeading(180.0); }
		if (How != Open) { PressMove(Duel.Golem, EMonsterMove::Guard); }
		bool bFlew = false;
		double OpenFor = 0.0;
		Duel.RunUp();
		Duel.Arena.Run(4.0, [&]
		{
			if (Duel.Golem->GetHealth() == 4800.0 && StateOf(Duel.Fenrir) == EMonsterState::Free)
			{
				FDuel::Run(Duel.Fenrir);
				if (Duel.Between() < 65.0) { Tap(Duel.Fenrir, EMonsterMove::Heavy); }
			}
			bFlew |= StateOf(Duel.Golem) == EMonsterState::Launched;
			OpenFor += StateOf(Duel.Fenrir) == EMonsterState::Staggered ? Duel.Arena.Frame : 0.0;
		});
		const double Moved = Flat(Duel.Golem).Size(), Cost = 4800.0 - Duel.Golem->GetHealth();
		AddInfo(FString::Printf(TEXT("Rammed %s: costs him %.0f, moves him %.1f m, she is open %.1f s"),
			How == Open ? TEXT("unguarded") : How == Front ? TEXT("into the brace") : TEXT("from behind the brace"), Cost, Moved, OpenFor));
		if (How == Front)
		{
			TestFalse(TEXT("A braced front isn't launched"), bFlew);
			TestTrue(TEXT("Only a little comes through"), Cost > 0.0 && Cost < 40.0);
			TestTrue(TEXT("It shoves him a little"), Moved > 0.1 && Moved < 8.0);
			TestTrue(TEXT("Still braced"), StateOf(Duel.Golem) == EMonsterState::Acting);
			TestTrue(TEXT("She is open for a moment"), OpenFor > 0.8);
			ReleaseMove(Duel.Golem, EMonsterMove::Guard);
			Duel.Arena.Run(0.5);
			TestTrue(TEXT("Letting go ends it"), StateOf(Duel.Golem) == EMonsterState::Free);
		}
		else
		{
			TestTrue(TEXT("Without a braced front he flies"), bFlew && Cost == 110.0 && OpenFor == 0.0);
		}
	}

	// Weaker than third gear only launches him from behind.
	for (const bool bBehind : { false, true })
	{
		FDuel Duel;
		if (!Duel.Start(*this, FVector::ZeroVector, FVector(32, 0, 0))) { return false; }
		if (bBehind) { Duel.Golem->GetMonsterMovement()->SetHeading(180.0); }
		Tap(Duel.Fenrir, EMonsterMove::Heavy);
		bool bFlew = false;
		Duel.Arena.Run(2.0, [&] { bFlew |= StateOf(Duel.Golem) == EMonsterState::Launched; });
		TestEqual(TEXT("A standing ram launches him only from behind"), bFlew, bBehind);
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuChargeTest, "Move.Charge")

bool FKaijuChargeTest::RunTest(const FString&)
{
	double Damage[2] = {}, Speeds[2] = {};
	for (int32 Held = 0; Held < 2; ++Held)
	{
		FDuel Duel;
		if (!Duel.Start(*this, FVector::ZeroVector, FVector(34, 0, 0))) { return false; }
		PressMove(Duel.Golem, EMonsterMove::Heavy);
		if (!Held) { Duel.Arena.Run(0.1); ReleaseMove(Duel.Golem, EMonsterMove::Heavy); }
		const double Time = Duel.Arena.TimeUntil([&] { return Duel.Fenrir->GetHealth() < 3200.0; }, [] {}) + (Held ? 0.0 : 0.1);
		Damage[Held] = 3200.0 - Duel.Fenrir->GetHealth();
		Duel.Arena.TimeUntil([&] { return Speed(Duel.Fenrir) > 1.0; }, [] {});
		Speeds[Held] = Duel.Fenrir->GetVelocity().Size() / Kaiju::Metre;
		AddInfo(FString::Printf(TEXT("%s: lands after %.2f s for %.0f, launches at %.0f m/s"), Held ? TEXT("Held") : TEXT("Tapped"), Time, Damage[Held], Speeds[Held]));
		TestEqual(TEXT("On time"), Time, Held ? 2.1 : 0.9, 0.05);
	}
	TestEqual(TEXT("A tap is the plain blow"), Damage[0], 140.0);
	TestEqual(TEXT("A full charge does 1.6 times that"), Damage[1], 224.0, 1.0);
	TestEqual(TEXT("and launches 1.6 times as fast"), Speeds[1] / Speeds[0], 1.6, 0.03);
	return true;
}

KAIJU_WORLD_TEST(FKaijuHurlTest, "Move.Hurl")

bool FKaijuHurlTest::RunTest(const FString&)
{
	// Thrown to his left, through two weak buildings.
	FDuel Duel;
	if (!Duel.Start(*this, FVector::ZeroVector, FVector(28, 0, 0))) { return false; }
	ADestructibleBuilding* First = Put(Duel.Arena, EBuildingClass::Weak, FVector(0, 70, 0));
	ADestructibleBuilding* Second = Put(Duel.Arena, EBuildingClass::Weak, FVector(0, 122, 0));
	Tap(Duel.Golem, EMonsterMove::Grab);
	const double Caught = Duel.Arena.TimeUntil([&] { return StateOf(Duel.Fenrir) == EMonsterState::Held; }, [] {});
	TestEqual(TEXT("Closes his hands after half a second"), Caught, 0.5, 0.05);
	double Highest = 0.0, Furthest = 0.0;
	const double Lifted = Duel.Arena.TimeUntil([&] { return StateOf(Duel.Fenrir) != EMonsterState::Held; }, [&]
	{
		Duel.Golem->AddMovementInput(FVector(0, 1, 0));
		Highest = FMath::Max(Highest, Duel.Fenrir->GetFeet().Z / Kaiju::Metre);
		Furthest = FMath::Max(Furthest, Duel.Fenrir->GetMonsterMovement()->GetTornFrom());
	});
	TestEqual(TEXT("The throw does 60"), 3200.0 - Duel.Fenrir->GetHealth(), 60.0);
	const double Speed = Duel.Fenrir->GetVelocity().Size() / Kaiju::Metre;
	Duel.Arena.Run(6.0);
	const FVector2D At = Flat(Duel.Fenrir);
	AddInfo(FString::Printf(TEXT("Lifted %.0f m high for %.2f s (never more than %.1f m off his hands), thrown at %.0f m/s, lies at %.0f, %.0f; crashes cost %.0f"),
		Highest, Lifted, Furthest, Speed, At.X, At.Y, 3140.0 - Duel.Fenrir->GetHealth()));
	TestTrue(TEXT("Over his head"), Highest > 25.0);
	TestTrue(TEXT("Flies along the stick, not where he looked"), At.Y > 85.0 && FMath::Abs(At.X) < 20.0);
	TestTrue(TEXT("Through both weak buildings"), !First->IsStanding() && !Second->IsStanding());
	TestTrue(TEXT("Both are free again"), StateOf(Duel.Fenrir) == EMonsterState::Free && StateOf(Duel.Golem) == EMonsterState::Free);
	TestTrue(TEXT("and solid to each other"), !Duel.Fenrir->GetCapsuleComponent()->GetMoveIgnoreActors().Contains(Duel.Golem));
	return true;
}

KAIJU_WORLD_TEST(FKaijuGripTest, "Move.Grips")

bool FKaijuGripTest::RunTest(const FString&)
{
	{
		FDuel Duel;
		if (!Duel.Start(*this, FVector::ZeroVector, FVector(28, 0, 0))) { return false; }
		Tap(Duel.Golem, EMonsterMove::Grab);
		Duel.Arena.Run(0.25);
		Tap(Duel.Fenrir, EMonsterMove::Light);
		Duel.Arena.Run(0.6);
		TestTrue(TEXT("A bite stops a grab"), Duel.Heard(Duel.Golem, EMoveNews::Interrupted) == 1 && Duel.Heard(Duel.Golem, EMoveNews::Grabs) == 0);
	}
	{
		FDuel Duel;
		if (!Duel.Start(*this, FVector::ZeroVector, FVector(32, 0, 0))) { return false; }
		PressMove(Duel.Golem, EMonsterMove::Guard);
		Duel.Arena.Run(0.4);
		PressMove(Duel.Fenrir, EMonsterMove::Grab);
		Duel.Arena.Run(0.6);
		TestTrue(TEXT("A grab beats a brace"), StateOf(Duel.Golem) == EMonsterState::Held);
	}
	{
		// Pressing anything over and over gets her out before the throw.
		FDuel Duel;
		if (!Duel.Start(*this, FVector::ZeroVector, FVector(28, 0, 0))) { return false; }
		Tap(Duel.Golem, EMonsterMove::Grab);
		int32 Frames = 0;
		Duel.Arena.Run(2.0, [&]
		{
			if (++Frames % 4 == 0) { Tap(Duel.Fenrir, EMonsterMove::Light); }
			if (Duel.Heard(Duel.Golem, EMoveNews::Grabs) == 0) { Duel.Fenrir->GetMonsterMovement()->ReleaseAll(); }
		});
		TestTrue(TEXT("Whoever struggles isn't thrown"), Duel.Heard(Duel.Golem, EMoveNews::Throws) == 0);
	}
	for (const bool bHalt : { false, true })
	{
		// He is beaten, or the match ends, while he holds her up.
		FDuel Duel;
		if (!Duel.Start(*this, FVector::ZeroVector, FVector(28, 0, 0))) { return false; }
		Tap(Duel.Golem, EMonsterMove::Grab);
		Duel.Arena.TimeUntil([&] { return StateOf(Duel.Fenrir) == EMonsterState::Held; }, [] {});
		Duel.Arena.Run(0.5);
		for (AMonsterCharacter* One : { Duel.Golem, Duel.Fenrir })
		{
			if (bHalt) { One->GetMonsterMovement()->SetHalted(true); }
			else if (One == Duel.Golem) { One->Fall(); }
		}
		Duel.Arena.Run(2.5);
		TestTrue(TEXT("She is down on her feet"), StateOf(Duel.Fenrir) == EMonsterState::Free && Duel.Fenrir->GetMonsterMovement()->IsMovingOnGround() && !Duel.Fenrir->GetMonsterMovement()->GetHolder());
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuDragTest, "Move.Drag")

bool FKaijuDragTest::RunTest(const FString&)
{
	FDuel Duel;
	if (!Duel.Start(*this, FVector::ZeroVector, FVector(-230, 0, 0))) { return false; }
	ADestructibleBuilding* Weak = Put(Duel.Arena, EBuildingClass::Weak, FVector(45, 0, 0));
	Duel.RunUp();
	Duel.Arena.TimeUntil([&] { return Duel.Between() < 62.0; }, [&] { FDuel::Run(Duel.Fenrir); });
	PressMove(Duel.Fenrir, EMonsterMove::Grab);
	Duel.Arena.TimeUntil([&] { return StateOf(Duel.Golem) == EMonsterState::Held; }, [&] { FDuel::Run(Duel.Fenrir); });
	TestEqual(TEXT("The bite does 50"), 4800.0 - Duel.Golem->GetHealth(), 50.0);
	const double From = Flat(Duel.Golem).X;
	double Slowest = 1e9, Apart = 0.0;
	const double Time = Duel.Arena.TimeUntil([&] { return StateOf(Duel.Golem) != EMonsterState::Held; }, [&]
	{
		FDuel::Run(Duel.Fenrir);
		Slowest = FMath::Min(Slowest, Speed(Duel.Fenrir));
		Apart = FMath::Max(Apart, Duel.Between());
	});
	const double Dragged = Flat(Duel.Golem).X - From;
	Duel.Arena.Run(4.0);
	AddInfo(FString::Printf(TEXT("Drags him %.0f m in %.2f s, never slower than %.0f m/s nor further than %.0f m apart; he ends at %.0f m with %.0f"), Dragged, Time, Slowest, Apart, Flat(Duel.Golem).X, Duel.Golem->GetHealth()));
	TestEqual(TEXT("For as long as she can"), Time, 1.6, 0.15);
	TestTrue(TEXT("Along her way"), Dragged > 30.0);
	TestTrue(TEXT("Through a weak building"), !Weak->IsStanding() && Duel.Golem->GetHealth() < 4750.0);
	TestTrue(TEXT("and both go on"), StateOf(Duel.Fenrir) == EMonsterState::Free && StateOf(Duel.Golem) == EMonsterState::Free);

	// Letting go of the button lets go of him, and he can't be bitten again at once.
	FDuel Short;
	if (!Short.Start(*this, FVector::ZeroVector, FVector(32, 0, 0))) { return false; }
	PressMove(Short.Fenrir, EMonsterMove::Grab);
	Short.Arena.TimeUntil([&] { return StateOf(Short.Golem) == EMonsterState::Held; }, [] {});
	ReleaseMove(Short.Fenrir, EMonsterMove::Grab);
	TestTrue(TEXT("A tap is a short tug"), Short.Arena.TimeUntil([&] { return StateOf(Short.Golem) != EMonsterState::Held; }, [] {}) < 0.6);
	TestFalse(TEXT("Safe for a while"), Short.Golem->GetMonsterMovement()->GetFight().CanBeGrabbed());
	return true;
}

KAIJU_WORLD_TEST(FKaijuDragCrashTest, "Move.DragCrash")

bool FKaijuDragCrashTest::RunTest(const FString&)
{
	// Past a tower that she misses and he doesn't. How hard he hits it is up to her, and not to the computer the game runs on.
	double Smooth = 0.0;
	for (const float Rate : { 120.f, 60.f, 45.f, 30.f, 20.f })
	{
		FDuel Duel;
		Duel.Arena.Frame = 1.f / Rate;
		// He stands a little to her right, so that is the side he hangs on.
		if (!Duel.Start(*this, FVector(0, 4, 0), FVector(-230, 0, 0))) { return false; }
		Duel.Fenrir->GetMonsterMovement()->SetHeading(0.0);
		Put(Duel.Arena, EBuildingClass::Strong, FVector(45, 32, 0));
		double Hardest = 0.0;
		Duel.Golem->GetMonsterMovement()->OnCrash.AddLambda([&](const FMonsterCrash& Crash) { Hardest = FMath::Max(Hardest, Crash.Speed); });
		Duel.RunUp();
		// Early enough that her jaws close before she runs into him.
		Duel.Arena.TimeUntil([&] { return Duel.Between() < 70.0; }, [&] { FDuel::Run(Duel.Fenrir); });
		PressMove(Duel.Fenrir, EMonsterMove::Grab);
		Duel.Arena.TimeUntil([&] { return StateOf(Duel.Golem) == EMonsterState::Held; }, [&] { FDuel::Run(Duel.Fenrir); });
		const double Before = Duel.Golem->GetHealth();
		Duel.Arena.TimeUntil([&] { return StateOf(Duel.Golem) != EMonsterState::Held; }, [&] { FDuel::Run(Duel.Fenrir); });
		const double Cost = Before - Duel.Golem->GetHealth();
		AddInfo(FString::Printf(TEXT("At %.0f frames per second he hits it with %.0f m/s, which costs him %.0f"), Rate, Hardest, Cost));
		TestTrue(TEXT("He hits it"), Hardest > 20.0);
		if (Rate == 120.f)
		{
			Smooth = Hardest;
		}
		TestEqual(FString::Printf(TEXT("As hard at %.0f frames per second as at 120"), Rate), Hardest, Smooth, Smooth * 0.2);
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuDragWhirlTest, "Move.DragWhirl")

bool FKaijuDragWhirlTest::RunTest(const FString&)
{
	// She stands there, bites and throws herself round, and he meets the tower beside them. He is three times as heavy as she is.
	double Smooth = 0.0;
	for (const float Rate : { 120.f, 60.f, 30.f, 20.f })
	{
		FDuel Duel;
		Duel.Arena.Frame = 1.f / Rate;
		if (!Duel.Start(*this, FVector::ZeroVector, FVector(-36, 0, 0))) { return false; }
		Put(Duel.Arena, EBuildingClass::Strong, FVector(-10, 46, 0));
		double Hardest = 0.0, Fastest = 0.0, Furthest = 0.0;
		Duel.Golem->GetMonsterMovement()->OnCrash.AddLambda([&](const FMonsterCrash& Crash) { Hardest = FMath::Max(Hardest, Crash.Speed); });
		PressMove(Duel.Fenrir, EMonsterMove::Grab);
		Duel.Arena.TimeUntil([&] { return StateOf(Duel.Golem) == EMonsterState::Held; }, [] {});
		const double Before = Duel.Golem->GetHealth();
		Duel.Fenrir->GetMonsterMovement()->SetSprint(true);
		Duel.Arena.TimeUntil([&] { return StateOf(Duel.Golem) != EMonsterState::Held; }, [&]
		{
			Duel.Fenrir->AddMovementInput(FVector(-1, 1, 0));
			Fastest = FMath::Max(Fastest, Speed(Duel.Golem));
			Furthest = FMath::Max(Furthest, Duel.Golem->GetMonsterMovement()->GetTornFrom());
		});
		const double Cost = Before - Duel.Golem->GetHealth();
		AddInfo(FString::Printf(TEXT("At %.0f frames per second he swings round at up to %.0f m/s, never more than %.1f m off her jaws, and hits it with %.0f m/s, which costs him %.0f"), Rate, Fastest, Furthest, Hardest, Cost));
		TestTrue(TEXT("He hits it, no harder than when she runs him into one"), Hardest > 15.0 && Hardest <= 60.0);
		Smooth = Rate == 120.f ? Hardest : Smooth;
		TestEqual(FString::Printf(TEXT("As hard at %.0f frames per second as at 120"), Rate), Hardest, Smooth, Smooth * 0.2);
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuRollTest, "Move.Avalanche")

bool FKaijuRollTest::RunTest(const FString&)
{
	FDuel Duel;
	if (!Duel.Start(*this, FVector::ZeroVector, FVector(0, 300, 0))) { return false; }
	Duel.Golem->GetMonsterMovement()->SetHeading(0.0);
	ADestructibleBuilding* Weak = Put(Duel.Arena, EBuildingClass::Weak, FVector(110, 0, 0));
	ADestructibleBuilding* Strong = Put(Duel.Arena, EBuildingClass::Strong, FVector(200, 0, 0));
	Tap(Duel.Golem, EMonsterMove::Travel);
	double Fastest = 0.0;
	const double Rolled = Duel.Arena.TimeUntil([&] { return StateOf(Duel.Golem) == EMonsterState::Staggered || StateOf(Duel.Golem) == EMonsterState::Free; }, [&]
	{
		Duel.Golem->AddMovementInput(FVector::ForwardVector);
		Fastest = FMath::Max(Fastest, Speed(Duel.Golem));
	});
	AddInfo(FString::Printf(TEXT("Rolls up to %.0f m/s; meets the tower after %.1f s and stops at %.0f m, tower %.0f health; costs him %.0f"), Fastest, Rolled, Flat(Duel.Golem).X, Strong->GetHealth(), 4800.0 - Duel.Golem->GetHealth()));
	TestTrue(TEXT("Faster than he runs"), Fastest > 36.0 && Fastest <= 40.5);
	TestTrue(TEXT("Through a weak one"), !Weak->IsStanding());
	TestTrue(TEXT("A strong one stops him"), Strong->IsStanding() && Strong->GetHealth() < 700.0 && Flat(Duel.Golem).X < 185.0);

	// Rolls over her, and stops on the second press.
	FDuel Hit;
	if (!Hit.Start(*this, FVector::ZeroVector, FVector(100, 0, 0))) { return false; }
	Tap(Hit.Golem, EMonsterMove::Travel);
	bool bFlew = false;
	Hit.Arena.Run(3.6, [&] { bFlew |= StateOf(Hit.Fenrir) == EMonsterState::Launched; });
	const double Cost = 3200.0 - Hit.Fenrir->GetHealth();
	TestTrue(FString::Printf(TEXT("Hurts by speed (%.0f) and launches"), Cost), Cost >= 40.0 && Cost <= 120.0 && bFlew);
	TestTrue(TEXT("Still rolling"), Hit.Golem->GetMonsterMovement()->IsRolling());
	Tap(Hit.Golem, EMonsterMove::Travel);
	Hit.Arena.Run(0.1);
	TestFalse(TEXT("The second press ends it"), Hit.Golem->GetMonsterMovement()->IsRolling());
	Hit.Arena.Run(1.5);
	TestTrue(TEXT("On his feet"), StateOf(Hit.Golem) == EMonsterState::Free);
	return true;
}

KAIJU_WORLD_TEST(FKaijuSidestepTest, "Move.Sidestep")

bool FKaijuSidestepTest::RunTest(const FString&)
{
	{
		FDuel Duel;
		if (!Duel.Start(*this, FVector(0, 500, 0), FVector::ZeroVector)) { return false; }
		Duel.Fenrir->GetMonsterMovement()->SetHeading(0.0);
		Duel.RunUp();
		const double Before = Speed(Duel.Fenrir), FromY = Flat(Duel.Fenrir).Y;
		Tap(Duel.Fenrir, EMonsterMove::Guard);
		double Slowest = 1e9;
		const double Time = Duel.Arena.TimeUntil([&] { return StateOf(Duel.Fenrir) == EMonsterState::Free; }, [&]
		{
			Duel.Fenrir->AddMovementInput(FVector(0, 1, 0));
			Slowest = FMath::Min(Slowest, Speed(Duel.Fenrir));
		});
		const double Aside = Flat(Duel.Fenrir).Y - FromY;
		AddInfo(FString::Printf(TEXT("Hops %.1f m aside in %.2f s at a run of %.0f m/s, %.0f after it"), Aside, Time, Before, Speed(Duel.Fenrir)));
		TestTrue(TEXT("About 18 m to the side"), Aside > 15.0 && Aside < 21.0);
		TestEqual(TEXT("Keeps third gear"), Duel.Fenrir->GetMonsterMovement()->GetMoveState().Gear, 3);
		TestTrue(TEXT("and her speed"), Speed(Duel.Fenrir) > Before * 0.93);
		Tap(Duel.Fenrir, EMonsterMove::Guard);
		TestTrue(TEXT("Not again at once"), Duel.Heard(Duel.Fenrir, EMoveNews::TooSoon) == 1);
	}
	{
		// Timed to his blow, which would reach her where she lands too.
		FDuel Duel;
		if (!Duel.Start(*this, FVector::ZeroVector, FVector(24, 0, 0))) { return false; }
		Tap(Duel.Golem, EMonsterMove::Heavy);
		Duel.Arena.Run(0.72);
		Tap(Duel.Fenrir, EMonsterMove::Guard);
		Duel.Arena.Run(1.0);
		TestEqual(TEXT("The blow misses her"), Duel.Fenrir->GetHealth(), 3200.0);
		TestTrue(TEXT("and it says so"), Duel.Heard(Duel.Fenrir, EMoveNews::Dodges) == 1);
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuGetAwayTest, "Move.GetsAway")

bool FKaijuGetAwayTest::RunTest(const FString&)
{
	for (const float Frame : { 1.f / 30.f, 1.f / 60.f, 1.f / 120.f })
	{
		// She has turned her back on him to run. He comes after her and punches as fast as he can, and she only thinks of hopping when the
		// second fist has knocked her back.
		FDuel Duel;
		Duel.Arena.Frame = Frame;
		if (!Duel.Start(*this, FVector::ZeroVector, FVector(44, 0, 0))) { return false; }
		Duel.Face(Duel.Fenrir, FVector(1, 0, 0));
		Duel.Fenrir->GetMonsterMovement()->SetSprint(true);
		double Health = Duel.Fenrir->GetHealth(), Time = 0.0, Presses = 0.0;
		int32 Fists = 0;
		Duel.Arena.Run(12.0, [&]
		{
			Time += Frame;
			if (Time > Presses)
			{
				Presses += 0.12;
				Tap(Duel.Golem, EMonsterMove::Light);
				if (Fists >= 2)
				{
					Tap(Duel.Fenrir, EMonsterMove::Guard);
				}
			}
			Duel.Golem->AddMovementInput(FVector(1, 0, 0));
			if (Fists >= 2)
			{
				Duel.Fenrir->AddMovementInput(FVector(1, 0, 0));
			}
			Fists += Duel.Fenrir->GetHealth() < Health ? 1 : 0;
			Health = Duel.Fenrir->GetHealth();
		});
		TestTrue(FString::Printf(TEXT("%.0f fps: he hits her until she wants to get away"), 1.f / Frame), Fists >= 2);
		TestTrue(FString::Printf(TEXT("%.0f fps: then she does, after %d fists, and is %.0f m off"), 1.f / Frame, Fists, Duel.Between()), Fists <= 4 && Duel.Between() > 100.0);
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuWallKickTest, "Move.WallKick")

bool FKaijuWallKickTest::RunTest(const FString&)
{
	enum { Mirrored, Steered, NoWall };
	for (const int32 How : { Mirrored, Steered, NoWall })
	{
		FDuel Duel;
		if (!Duel.Start(*this, FVector(0, 600, 0), FVector::ZeroVector)) { return false; }
		Duel.Fenrir->GetMonsterMovement()->SetHeading(0.0);
		// She runs along a row and leaps off it.
		ADestructibleBuilding* House = How == NoWall ? nullptr : Put(Duel.Arena, EBuildingClass::Medium, FVector(310, -36, 0), 0.0, FVector2D(300, 34));
		Duel.RunUp();
		Duel.Arena.TimeUntil([&] { return Flat(Duel.Fenrir).X > 230.0; }, [&] { FDuel::Run(Duel.Fenrir); });
		const double Before = Speed(Duel.Fenrir);
		const FVector2D From = Flat(Duel.Fenrir);
		const FVector Stick = How == Steered ? FVector(-0.5, 1.0, 0).GetSafeNormal() : FVector::ZeroVector;
		Tap(Duel.Fenrir, EMonsterMove::Travel);
		double High = 0.0, NearestToWall = 1e9;
		const double Time = Duel.Arena.TimeUntil([&] { return StateOf(Duel.Fenrir) == EMonsterState::Free; }, [&]
		{
			Duel.Fenrir->AddMovementInput(Stick);
			High = FMath::Max(High, Duel.Fenrir->GetFeet().Z / Kaiju::Metre);
			NearestToWall = FMath::Min(NearestToWall, Flat(Duel.Fenrir).Y + 19.0);
		});
		const FVector2D Went = Flat(Duel.Fenrir) - From;
		const FVector2D Way = FVector2D(Duel.Fenrir->GetVelocity()).GetSafeNormal();
		AddInfo(FString::Printf(TEXT("%s: %.0f m/s before, %.0f after; %.2f s, %.0f m high, %.0f m on, leaves towards %.0f degrees; %.1f m from the wall"),
			How == Mirrored ? TEXT("Mirrored") : How == Steered ? TEXT("Steered") : TEXT("No wall"), Before, Speed(Duel.Fenrir), Time, High, Went.Size(), FMath::RadiansToDegrees(FMath::Atan2(Way.Y, Way.X)), NearestToWall));
		TestTrue(TEXT("Loses no speed"), Speed(Duel.Fenrir) > Before * 0.95);
		TestEqual(TEXT("nor her gear"), Duel.Fenrir->GetMonsterMovement()->GetMoveState().Gear, 3);
		TestTrue(TEXT("Leaves the ground"), High > 2.0);
		if (House)
		{
			TestTrue(TEXT("Off the wall itself"), NearestToWall < 10.5);
			TestTrue(TEXT("It suffers"), House->GetHealth() < 260.0);
			TestTrue(TEXT("Away from it"), Way.Y > 0.2 && (How == Steered) == (Way.X < 0.0));
		}
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuPounceTest, "Move.Pounce")

bool FKaijuPounceTest::RunTest(const FString&)
{
	{
		FDuel Duel;
		if (!Duel.Start(*this, FVector(0, 600, 0), FVector::ZeroVector)) { return false; }
		Duel.Fenrir->GetMonsterMovement()->SetHeading(0.0);
		Duel.RunUp();
		const double From = Flat(Duel.Fenrir).X;
		Tap(Duel.Fenrir, EMonsterMove::Signature);
		Duel.Arena.TimeUntil([&] { return StateOf(Duel.Fenrir) == EMonsterState::Staggered; }, [&] { FDuel::Run(Duel.Fenrir); });
		const double Leapt = Flat(Duel.Fenrir).X - From;
		const double Open = Duel.Arena.TimeUntil([&] { return StateOf(Duel.Fenrir) == EMonsterState::Free; }, [&] { FDuel::Run(Duel.Fenrir); });
		AddInfo(FString::Printf(TEXT("Third gear: leaps %.0f m, skids to %.0f m, open %.2f s"), Leapt, Flat(Duel.Fenrir).X - From, Open));
		TestTrue(TEXT("A long leap"), Leapt > 100.0 && Leapt < 145.0);
		TestEqual(TEXT("A miss opens her for a second"), Open, 1.0, 0.1);
		TestTrue(TEXT("and takes speed and gears"), Speed(Duel.Fenrir) < 4.0 && Duel.Fenrir->GetMonsterMovement()->GetMoveState().Gear == 0);
		TestTrue(TEXT("It says so"), Duel.Heard(Duel.Fenrir, EMoveNews::Misses) == 1);
	}
	{
		// 18 degrees off, from standing
		FDuel Duel;
		if (!Duel.Start(*this, FVector(52, 17, 0), FVector::ZeroVector)) { return false; }
		Duel.Fenrir->GetMonsterMovement()->SetHeading(0.0);
		Tap(Duel.Fenrir, EMonsterMove::Signature);
		bool bStaggered = false;
		Duel.Arena.Run(2.0, [&] { bStaggered |= StateOf(Duel.Golem) == EMonsterState::Staggered; });
		TestEqual(TEXT("A little help finds him: 60 damage"), 4800.0 - Duel.Golem->GetHealth(), 60.0);
		TestTrue(TEXT("Too heavy to pin, he staggers"), bStaggered);
	}
	{
		// Someone her own size is pinned.
		FArena Arena;
		if (!Arena.Start(*this)) { return false; }
		AMonsterCharacter* One = Arena.Add(EMonsterKind::Fenrir);
		AMonsterCharacter* Other = Arena.Add(EMonsterKind::Fenrir, FVector(60, 0, 0));
		Tap(One, EMonsterMove::Signature);
		bool bPinned = false;
		Arena.Run(2.0, [&] { bPinned |= StateOf(Other) == EMonsterState::Pinned; });
		TestTrue(TEXT("A light rival is pinned"), bPinned);
	}
	{
		FDuel Duel;
		if (!Duel.Start(*this, FVector(0, 600, 0), FVector::ZeroVector)) { return false; }
		Duel.Fenrir->GetMonsterMovement()->SetHeading(0.0);
		ADestructibleBuilding* Weak = Put(Duel.Arena, EBuildingClass::Weak, FVector(270, 0, 0));
		ADestructibleBuilding* Strong = Put(Duel.Arena, EBuildingClass::Strong, FVector(330, 0, 0));
		Duel.RunUp();
		Duel.Arena.TimeUntil([&] { return Flat(Duel.Fenrir).X > 205.0; }, [&] { FDuel::Run(Duel.Fenrir); });
		Tap(Duel.Fenrir, EMonsterMove::Signature);
		Duel.Arena.Run(3.0);
		AddInfo(FString::Printf(TEXT("Through a house into a tower costs her %.0f, she stands at %.0f"), 3200.0 - Duel.Fenrir->GetHealth(), Flat(Duel.Fenrir).X));
		TestTrue(TEXT("Through the weak one"), !Weak->IsStanding());
		TestTrue(TEXT("The strong one hurts her"), Duel.Fenrir->GetHealth() < 3200.0 && Strong->IsStanding() && Flat(Duel.Fenrir).X < 315.0);
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuRebuildTest, "Move.Rebuild")

bool FKaijuRebuildTest::RunTest(const FString&)
{
	FDuel Duel;
	if (!Duel.Start(*this, FVector::ZeroVector, FVector(200, 0, 0))) { return false; }
	Duel.Golem->Hurt(1000.0);
	Tap(Duel.Golem, EMonsterMove::Signature);
	Duel.Arena.Run(0.2);
	TestTrue(TEXT("Without rubble he only refuses"), Duel.Heard(Duel.Golem, EMoveNews::NeedsRubble) == 1 && StateOf(Duel.Golem) == EMonsterState::Free);

	City(Duel.Arena).Hit(*Put(Duel.Arena, EBuildingClass::Weak, FVector(60, 0, 0)), Blow(FVector2D(1, 0), 999.0));
	Duel.Arena.Run(6.0);
	const int32 Piles = City(Duel.Arena).GetPiles().Num();
	TestTrue(TEXT("There is rubble"), Piles > 0);
	Duel.Golem->SetActorLocation(City(Duel.Arena).GetPiles()[0]->GetActorLocation() + FVector(-26.0 * Kaiju::Metre, 0, 30.0 * Kaiju::Metre));
	Duel.Arena.Run(2.0);

	// Any hit stops it, and the pile stays.
	const double Before = Duel.Golem->GetHealth();
	Tap(Duel.Golem, EMonsterMove::Signature);
	Duel.Arena.Run(0.6);
	TestTrue(TEXT("Rebuilding"), StateOf(Duel.Golem) == EMonsterState::Acting);
	FStrikeOutcome Bite;
	Bite.Reaction = EHitReaction::Flinch;
	Bite.FlinchTime = 0.1;
	Duel.Golem->GetMonsterMovement()->TakeHit(Bite);
	Duel.Arena.Run(1.5);
	TestTrue(TEXT("Interrupted"), Duel.Golem->GetHealth() == Before && City(Duel.Arena).GetPiles().Num() == Piles);

	Tap(Duel.Golem, EMonsterMove::Signature);
	const double Time = Duel.Arena.TimeUntil([&] { return Duel.Golem->GetHealth() > Before; }, [] {});
	TestEqual(TEXT("After 1.2 seconds"), Time, 1.2, 0.05);
	Duel.Arena.Run(2.0);
	TestEqual(TEXT("240 health, once"), Duel.Golem->GetHealth() - Before, 240.0);
	TestEqual(TEXT("The pile is gone"), City(Duel.Arena).GetPiles().Num(), Piles - 1);
	return true;
}

KAIJU_WORLD_TEST(FKaijuLandslideTest, "Move.Landslide")

bool FKaijuLandslideTest::RunTest(const FString&)
{
	FDuel Duel;
	if (!Duel.Start(*this, FVector::ZeroVector, FVector(0, 45, 0))) { return false; }
	ADestructibleBuilding* Damaged[] = { Put(Duel.Arena, EBuildingClass::Medium, FVector(90, 0, 0)), Put(Duel.Arena, EBuildingClass::Medium, FVector(-90, 30, 0)) };
	ADestructibleBuilding* Whole = Put(Duel.Arena, EBuildingClass::Medium, FVector(0, -90, 0));
	ADestructibleBuilding* Far = Put(Duel.Arena, EBuildingClass::Medium, FVector(400, 0, 0));
	for (ADestructibleBuilding* One : { Damaged[0], Damaged[1], Far }) { City(Duel.Arena).Hit(*One, Blow(FVector2D(0, 1), 180.0)); }

	Tap(Duel.Golem, EMonsterMove::Ultimate);
	TestTrue(TEXT("Not without a full meter"), Duel.Heard(Duel.Golem, EMoveNews::NeedsMeter) == 1);
	Duel.Golem->SetUltimate(1.0);
	Tap(Duel.Golem, EMonsterMove::Ultimate);
	const double Time = Duel.Arena.TimeUntil([&] { return Duel.Fenrir->GetHealth() < 3200.0; }, [] {});
	TestEqual(TEXT("After 1.5 seconds"), Time, 1.5, 0.05);
	TestEqual(TEXT("100 damage"), 3200.0 - Duel.Fenrir->GetHealth(), 100.0);
	TestTrue(TEXT("Away from him"), Duel.Fenrir->GetMonsterMovement()->GetFight().State == EMonsterState::Launched && Duel.Fenrir->GetVelocity().Y > 0.0);
	TestEqual(TEXT("The meter is empty, and stays empty"), Duel.Golem->GetUltimate(), 0.0);
	Duel.Arena.Run(0.2);
	for (const ADestructibleBuilding* One : Damaged)
	{
		const FVector2D Away = One->GetFootprint().Center.GetSafeNormal();
		TestTrue(TEXT("What is damaged topples away from him"), !One->IsStanding() && (One->GetFall().Direction | Away) > 0.9);
	}
	TestTrue(TEXT("Nothing else does"), Whole->IsStanding() && Far->IsStanding());

	// What is whole and close is hit like everyone else, on every side of him.
	FDuel Close;
	if (!Close.Start(*this, FVector::ZeroVector, FVector(0, 300, 0))) { return false; }
	ADestructibleBuilding* Behind = Put(Close.Arena, EBuildingClass::Weak, FVector(0, -50, 0));
	ADestructibleBuilding* Beside = Put(Close.Arena, EBuildingClass::Medium, FVector(60, 0, 0));
	Close.Golem->SetUltimate(1.0);
	Tap(Close.Golem, EMonsterMove::Ultimate);
	Close.Arena.Run(1.8);
	TestTrue(TEXT("A weak one falls, away from him"), !Behind->IsStanding() && Behind->GetFall().Direction.Y < -0.9);
	TestTrue(TEXT("A medium one is damaged"), Beside->GetState() == EBuildingState::Damaged);
	return true;
}

KAIJU_WORLD_TEST(FKaijuUnchainedTest, "Move.Unchained")

bool FKaijuUnchainedTest::RunTest(const FString&)
{
	FDuel Duel;
	if (!Duel.Start(*this, FVector(0, 900, 0), FVector::ZeroVector)) { return false; }
	Duel.Fenrir->GetMonsterMovement()->SetHeading(0.0);
	Duel.Fenrir->SetUltimate(1.0);
	Tap(Duel.Fenrir, EMonsterMove::Ultimate);
	Duel.Arena.Run(0.9, [&] { FDuel::Run(Duel.Fenrir); });
	UMonsterMovementComponent* Legs = Duel.Fenrir->GetMonsterMovement();
	TestEqual(TEXT("Third gear at once"), Legs->GetMoveState().Gear, 3);
	TestEqual(TEXT("The meter is empty"), Duel.Fenrir->GetUltimate(), 0.0);
	int32 Lowest = 3;
	double Fastest = 0.0, Time = 0.0;
	Duel.Arena.TimeUntil([&] { return Legs->GetUnchained() <= 0.0; }, [&]
	{
		// Zigzags hard, and is hit on the way.
		Time += Duel.Arena.Frame;
		Duel.Fenrir->AddMovementInput(FMath::Fmod(Time, 1.2) < 0.6 ? FVector(0.2, 1, 0) : FVector(0.2, -1, 0));
		if (FMath::IsNearlyEqual(Time, 3.0, 0.009))
		{
			FStrikeOutcome Hit;
			Hit.Reaction = EHitReaction::Flinch;
			Hit.FlinchTime = 0.1;
			Hit.bDropsGears = true;
			Legs->TakeHit(Hit);
		}
		Lowest = FMath::Min(Lowest, Legs->GetMoveState().Gear);
		Fastest = FMath::Max(Fastest, Speed(Duel.Fenrir));
	});
	AddInfo(FString::Printf(TEXT("Unchained for %.1f s more, up to %.0f m/s"), Time, Fastest));
	TestEqual(TEXT("For six seconds"), Time + 0.1, 6.0, 0.1);
	TestEqual(TEXT("Nothing takes a gear"), Lowest, 3);
	return true;
}

KAIJU_WORLD_TEST(FKaijuGlanceTest, "Move.UnchainedWalls")

bool FKaijuGlanceTest::RunTest(const FString&)
{
	// Six seconds with the stick held straight into one thing after another. She may never stand still; only a dead end makes her turn on the spot for a moment.
	enum { Small, Middle, Tower, Slanted, Corner, Edge, Closed, Alley, Gap, Recess };
	const TCHAR* Names[] = { TEXT("a small house"), TEXT("a middle house"), TEXT("a tower"), TEXT("a slanted tower"), TEXT("a corner"), TEXT("the edge of the arena"), TEXT("a dead end"), TEXT("a narrow alley"), TEXT("a gap between two towers"), TEXT("a tower that stands back") };
	for (const int32 What : { Small, Middle, Tower, Slanted, Corner, Edge, Closed, Alley, Gap, Recess })
	{
		double Far[2] = {};
		for (int32 Rate = 0; Rate < 2; ++Rate)
		{
			FDuel Duel;
			if (!Duel.Start(*this, FVector(-900, 0, 0), FVector::ZeroVector)) { return false; }
			Duel.Arena.Frame = Rate ? 1.f / 120.f : 1.f / 30.f;
			UMonsterMovementComponent* Legs = Duel.Fenrir->GetMonsterMovement();
			Legs->SetHeading(0.0);
			ADestructibleBuilding* House = nullptr;
			if (What == Small) { House = Put(Duel.Arena, EBuildingClass::Weak, FVector(60, 0, 0)); }
			else if (What == Middle) { House = Put(Duel.Arena, EBuildingClass::Medium, FVector(60, 0, 0)); }
			else if (What == Edge) { Duel.Arena.AddBox(FVector(90, 0, 100), FVector(10, 900, 200), ECC_Building); }
			else if (What == Alley || What == Gap)
			{
				// 13 m wide, and she is 16
				for (const double Side : { -46.6, 46.6 }) { House = Put(Duel.Arena, What == Alley ? EBuildingClass::Medium : EBuildingClass::Strong, FVector(100, Side, 0), 0.0, FVector2D(120, 80)); }
			}
			else if (What == Recess)
			{
				// As the towers of the city stand in a row: 12 m deep, and too short for her to come round in it
				for (const double Side : { -140.0, -47.0, 0.0, 47.0, 140.0 }) { House = Put(Duel.Arena, EBuildingClass::Strong, FVector(Side == 0.0 ? 102 : 90, Side + 8.0, 0), 0.0, FVector2D(60, FMath::Abs(Side) > 100.0 ? 140 : 44)); }
			}
			else { House = ADestructibleBuilding::Spawn(*Duel.Arena.Wrapper.GetTestWorld(), *UBuildingData::MakeBlock(EBuildingClass::Strong, FVector2D(40, What == Tower ? 700 : 240), 200.0, 20.0), FVector(90, 0, 0) * Kaiju::Metre, What == Slanted ? 25.0 : 0.0); }
			if (What == Corner || What == Closed) { Put(Duel.Arena, EBuildingClass::Strong, FVector(20, 140, 0), 0.0, FVector2D(180, 40)); }
			if (What == Closed) { Put(Duel.Arena, EBuildingClass::Strong, FVector(20, -60, 0), 0.0, FVector2D(180, 40)); }
			Duel.Fenrir->SetUltimate(1.0);
			Tap(Duel.Fenrir, EMonsterMove::Ultimate);
			Duel.Arena.Run(1.6, [&] { Duel.Fenrir->AddMovementInput(FVector(1, 0, 0)); });
			double Slowest = 1e9, Sum = 0.0, Time = 0.0, Still = 0.0;
			Duel.Arena.TimeUntil([&] { return Legs->GetUnchained() <= 0.0; }, [&]
			{
				Duel.Fenrir->AddMovementInput(FVector(1, 0, 0));
				const double Now = Speed(Duel.Fenrir);
				Slowest = FMath::Min(Slowest, Now);
				Sum += Now * Duel.Arena.Frame;
				Time += Duel.Arena.Frame;
				Still += Now < 20.0 ? Duel.Arena.Frame : 0.0;
			});
			Far[Rate] = Sum / Time;
			AddInfo(FString::Printf(TEXT("Into %s at %d frames: %.0f m/s on average, never below %.0f, slow for %.2f s, ends at %.0f %.0f, house at %.0f of its health"),
				Names[What], Rate ? 120 : 30, Far[Rate], Slowest, Still, Flat(Duel.Fenrir).X, Flat(Duel.Fenrir).Y, House ? House->GetHealth() : 0.0));
			TestTrue(TEXT("She keeps running"), What == Closed || What == Recess ? Far[Rate] > 45.0 && Still < 0.7 : Far[Rate] > 55.0 && Slowest > 40.0);
			TestEqual(TEXT("It costs her nothing"), Duel.Fenrir->GetHealth(), 3200.0);
			if (What == Small) { TestFalse(TEXT("Nothing small stands behind her"), House->IsStanding()); }
			if (What == Middle) { TestTrue(TEXT("Out on the other side of the middle one, which is damaged"), Flat(Duel.Fenrir).X > 200.0 && House->GetState() == EBuildingState::Damaged); }
			if (What == Tower) { TestTrue(TEXT("A tower stands, with a scratch, and she runs along it"), House->IsStanding() && House->GetHealth() < 700.0 && FMath::Abs(Flat(Duel.Fenrir).Y) > 200.0); }
		}
		TestEqual(TEXT("At every frame rate"), Far[0], Far[1], 8.0);
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuTurnInsideTest, "Move.UnchainedInside")

bool FKaijuTurnInsideTest::RunTest(const FString&)
{
	// Someone who stops in a house is pushed out of it, but she runs out by herself: here to the front, while she still slides backwards.
	double Took[2] = {};
	for (const bool bHouse : { false, true })
	{
		FDuel Duel;
		if (!Duel.Start(*this, FVector(-900, 0, 0), FVector::ZeroVector)) { return false; }
		UMonsterMovementComponent* Legs = Duel.Fenrir->GetMonsterMovement();
		Legs->SetHeading(0.0);
		if (bHouse) { Put(Duel.Arena, EBuildingClass::Medium, FVector(110, 0, 0), 0.0, FVector2D(130, 40)); }
		Duel.Fenrir->SetUltimate(1.0);
		Tap(Duel.Fenrir, EMonsterMove::Ultimate);
		Duel.Arena.TimeUntil([&] { return Flat(Duel.Fenrir).X > 90.0; }, [&] { FDuel::Run(Duel.Fenrir); });
		Legs->Velocity = FVector(-12, 0, 0) * Kaiju::Metre;
		Took[bHouse] = Duel.Arena.TimeUntil([&] { return Flat(Duel.Fenrir).X > 150.0; }, [&] { FDuel::Run(Duel.Fenrir); });
	}
	AddInfo(FString::Printf(TEXT("60 m on after %.2f s on the street and %.2f s in a house"), Took[0], Took[1]));
	TestEqual(TEXT("The house costs her no time"), Took[1], Took[0], 0.1);
	return true;
}

KAIJU_WORLD_TEST(FKaijuMoveFrameRateTest, "Move.FrameRate")

bool FKaijuMoveFrameRateTest::RunTest(const FString&)
{
	// The same presses at the same times: every move has to take everyone to the same place for the same price.
	struct FEnd
	{
		FVector2D Golem, Fenrir;
		double Lost[2];
	};
	const TCHAR* Names[] = { TEXT("Light"), TEXT("Heavy"), TEXT("Guard"), TEXT("Grab"), TEXT("Travel"), TEXT("Signature"), TEXT("Ultimate") };
	for (const bool bHers : { false, true })
	{
		for (int32 Move = 0; Move < MonsterMoves; ++Move)
		{
			TArray<FEnd> Ends;
			for (const int32 Rate : { 30, 120 })
			{
				FDuel Duel;
				if (!Duel.Start(*this, FVector::ZeroVector, FVector(bHers ? -52 : 32, 6, 0))) { return false; }
				Duel.Arena.Frame = 1.f / Rate;
				Put(Duel.Arena, EBuildingClass::Weak, FVector(20, 90, 0));
				Put(Duel.Arena, EBuildingClass::Medium, FVector(-20, -60, 0), 0.0, FVector2D(120, 30));
				AMonsterCharacter* Mover = bHers ? Duel.Fenrir : Duel.Golem;
				Mover->SetUltimate(1.0);
				Mover->GetMonsterMovement()->SetSprint(true);
				Duel.Arena.Run(0.3, [&] { FDuel::Run(Mover); });
				PressMove(Mover, (EMonsterMove)Move);
				Duel.Arena.Run(0.6, [&] { FDuel::Run(Mover); });
				ReleaseMove(Mover, (EMonsterMove)Move);
				Duel.Arena.Run(5.0);
				Ends.Add({ Flat(Duel.Golem), Flat(Duel.Fenrir), { 4800.0 - Duel.Golem->GetHealth(), 3200.0 - Duel.Fenrir->GetHealth() } });
			}
			const double Off = FMath::Max(FVector2D::Distance(Ends[0].Golem, Ends[1].Golem), FVector2D::Distance(Ends[0].Fenrir, Ends[1].Fenrir));
			const double Cost = FMath::Max(FMath::Abs(Ends[0].Lost[0] - Ends[1].Lost[0]), FMath::Abs(Ends[0].Lost[1] - Ends[1].Lost[1]));
			AddInfo(FString::Printf(TEXT("%s %s: 30 and 120 fps end %.1f m and %.0f health apart (Golem lost %.0f, Fenrir %.0f)"), bHers ? TEXT("Fenrir") : TEXT("Golem"), Names[Move], Off, Cost, Ends[0].Lost[0], Ends[0].Lost[1]));
			TestTrue(FString::Printf(TEXT("%s ends in the same place"), Names[Move]), Off < 6.0);
			TestTrue(FString::Printf(TEXT("%s costs the same"), Names[Move]), Cost < 6.0);
		}
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuMeterTest, "Move.Meter")

bool FKaijuMeterTest::RunTest(const FString&)
{
	for (const bool bEnraged : { false, true })
	{
		FDuel Duel;
		if (!Duel.Start(*this, FVector::ZeroVector, FVector(34, 0, 0))) { return false; }
		if (bEnraged)
		{
			Duel.Golem->Fall();
			Duel.Golem->Rise(0.6);
			Duel.Arena.Run(2.0);
		}
		Tap(Duel.Golem, EMonsterMove::Heavy);
		Duel.Arena.Run(2.0);
		const double Damage = 3200.0 - Duel.Fenrir->GetHealth();
		TestEqual(TEXT("Rage adds 15 %"), Damage, bEnraged ? 161.0 : 140.0, 0.01);
		TestEqual(TEXT("The meter fills from what he deals"), Duel.Golem->GetUltimate(), Damage / 1500.0, 0.001);
		TestEqual(TEXT("and by half as much from what she takes"), Duel.Fenrir->GetUltimate(), Damage / 3000.0, 0.001);
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuThriceTest, "Move.HurtsThrice")

bool FKaijuThriceTest::RunTest(const FString&)
{
	// The blow, the crash, and the building that comes down after her.
	FDuel Duel;
	if (!Duel.Start(*this, FVector::ZeroVector, FVector(34, 0, 0))) { return false; }
	ADestructibleBuilding* House = Put(Duel.Arena, EBuildingClass::Medium, FVector(90, 0, 0));
	City(Duel.Arena).Hit(*House, Blow(FVector2D(0, 1), 150.0));
	bool bCrushed = false, bCrashed = false;
	Duel.Arena.Wrapper.GetTestWorld()->GetSubsystem<UKaijuCombatSubsystem>()->OnHit.AddLambda([&](const FKaijuHitEvent& Hit) { bCrushed |= Hit.bCrushed; bCrashed |= Hit.bCrash; });
	Tap(Duel.Golem, EMonsterMove::Heavy);
	Duel.Arena.Run(8.0);
	AddInfo(FString::Printf(TEXT("One blow through a building costs her %.0f in all; she lies at %.0f"), 3200.0 - Duel.Fenrir->GetHealth(), Flat(Duel.Fenrir).X));
	TestTrue(TEXT("Through it"), !House->IsStanding() && Flat(Duel.Fenrir).X > 110.0);
	TestTrue(TEXT("Crashed and crushed"), bCrashed && bCrushed);

	// Going through on his own feet, he is out before it falls.
	FDuel Roll;
	if (!Roll.Start(*this, FVector::ZeroVector, FVector(0, 400, 0))) { return false; }
	Roll.Golem->GetMonsterMovement()->SetHeading(0.0);
	Put(Roll.Arena, EBuildingClass::Medium, FVector(130, 0, 0));
	Tap(Roll.Golem, EMonsterMove::Travel);
	Roll.Arena.Run(9.0);
	TestEqual(TEXT("A boulder isn't buried by what it rolls through"), Roll.Golem->GetHealth(), 4800.0);
	return true;
}

KAIJU_WORLD_TEST(FKaijuSlipTest, "Move.Slips")

bool FKaijuSlipTest::RunTest(const FString&)
{
	{
		// Dodged is dodged, even where she lands within his reach.
		FDuel Duel;
		if (!Duel.Start(*this, FVector::ZeroVector, FVector(18, 0, 0))) { return false; }
		Tap(Duel.Golem, EMonsterMove::Grab);
		Duel.Arena.Run(0.2);
		Tap(Duel.Fenrir, EMonsterMove::Guard);
		Duel.Arena.Run(1.5);
		TestTrue(TEXT("Hands that missed her don't close on her after all"), Duel.Heard(Duel.Fenrir, EMoveNews::Dodges) == 1 && Duel.Heard(Duel.Golem, EMoveNews::Grabs) == 0);
	}
	{
		// From behind, where he can't roll over her first.
		FDuel Duel;
		if (!Duel.Start(*this, FVector::ZeroVector, FVector(-24, 0, 0))) { return false; }
		Duel.Golem->GetMonsterMovement()->SetHeading(0.0);
		Tap(Duel.Golem, EMonsterMove::Travel);
		Duel.Arena.Run(0.65);
		PressMove(Duel.Fenrir, EMonsterMove::Grab);
		Duel.Arena.Run(0.5);
		TestTrue(FString::Printf(TEXT("Nobody bites into a rolling boulder (state %d, her bite %d, %.0f m)"), (int32)StateOf(Duel.Golem), Duel.Heard(Duel.Fenrir, EMoveNews::Goes), Duel.Between()), Duel.Golem->GetMonsterMovement()->IsRolling() && Duel.Heard(Duel.Fenrir, EMoveNews::Goes) == 1);
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuPlantTest, "Move.OnTheRun")

bool FKaijuPlantTest::RunTest(const FString&)
{
	{
		FDuel Duel;
		if (!Duel.Start(*this, FVector::ZeroVector, FVector(400, 0, 0))) { return false; }
		Duel.Golem->GetMonsterMovement()->SetSprint(true);
		Duel.Arena.Run(4.0, [&] { FDuel::Run(Duel.Golem); });
		const double From = Flat(Duel.Golem).X;
		PressMove(Duel.Golem, EMonsterMove::Guard);
		Duel.Arena.Run(2.0, [&] { FDuel::Run(Duel.Golem); });
		const double Slid = Flat(Duel.Golem).X - From;
		TestTrue(FString::Printf(TEXT("Braced at full speed, he slides %.1f m"), Slid), Slid > 3.0 && Slid < 12.0);
	}
	{
		// He runs past the rubble as he reaches for it.
		FDuel Duel;
		if (!Duel.Start(*this, FVector(-120, 0, 0), FVector(400, 0, 0))) { return false; }
		Duel.Golem->Hurt(1000.0);
		City(Duel.Arena).Hit(*Put(Duel.Arena, EBuildingClass::Weak, FVector(0, 30, 0)), Blow(FVector2D(0, 1), 999.0));
		Duel.Arena.Run(6.0);
		Duel.Golem->GetMonsterMovement()->SetSprint(true);
		const double Reach = Duel.Golem->GetMonsterMovement()->GetFightStats().Signature.Within - 1.0;
		const auto Off = [&] { double Least = 1e9; for (const ARubblePile* Pile : City(Duel.Arena).GetPiles()) { Least = FMath::Min(Least, FVector2D::Distance(FVector2D(Pile->GetActorLocation()) / Kaiju::Metre, Flat(Duel.Golem))); } return Least; };
		Duel.Arena.TimeUntil([&] { return Flat(Duel.Golem).X > 0.0 && Off() > Reach - 2.0; }, [&] { FDuel::Run(Duel.Golem); });
		const double Before = Duel.Golem->GetHealth();
		Tap(Duel.Golem, EMonsterMove::Signature);
		TestTrue(TEXT("He starts"), StateOf(Duel.Golem) == EMonsterState::Acting);
		Duel.Arena.Run(2.0);
		TestEqual(TEXT("and gets what he reached for"), Duel.Golem->GetHealth() - Before, 240.0);
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuGoneTest, "Move.SomeoneGone")

bool FKaijuGoneTest::RunTest(const FString&)
{
	// Either of them disappears in the middle of a grip: a player leaves, or the level is cleared.
	for (const bool bDrag : { false, true })
	{
		for (const bool bHolderGoes : { false, true })
		{
			FDuel Duel;
			if (!Duel.Start(*this, FVector::ZeroVector, FVector(bDrag ? 32 : 28, 0, 0))) { return false; }
			AMonsterCharacter* Holder = bDrag ? Duel.Fenrir : Duel.Golem;
			AMonsterCharacter* Held = bDrag ? Duel.Golem : Duel.Fenrir;
			PressMove(Holder, EMonsterMove::Grab);
			Duel.Arena.TimeUntil([&] { return StateOf(Held) == EMonsterState::Held; }, [] {});
			Duel.Arena.Run(0.4);
			(bHolderGoes ? Holder : Held)->Destroy();
			AMonsterCharacter* Stays = bHolderGoes ? Held : Holder;
			Duel.Arena.Run(3.0);
			const FVector2D From = Flat(Stays);
			Duel.Arena.Run(2.0, [&] { Stays->AddMovementInput(FVector(0, 1, 0)); });
			TestTrue(FString::Printf(TEXT("%s, %s gone: the other one goes on"), bDrag ? TEXT("Drag") : TEXT("Hurl"), bHolderGoes ? TEXT("holder") : TEXT("held")),
				StateOf(Stays) == EMonsterState::Free && Stays->GetMonsterMovement()->IsMovingOnGround() && FVector2D::Distance(From, Flat(Stays)) > 8.0);
		}
	}

	// The wall she is on her way to, and the rubble he reaches for
	FDuel Duel;
	if (!Duel.Start(*this, FVector(0, 300, 0), FVector::ZeroVector)) { return false; }
	Duel.Fenrir->GetMonsterMovement()->SetHeading(0.0);
	ADestructibleBuilding* House = Put(Duel.Arena, EBuildingClass::Weak, FVector(50, 0, 0));
	Tap(Duel.Fenrir, EMonsterMove::Travel);
	Duel.Arena.Run(0.1);
	City(Duel.Arena).Hit(*House, Blow(FVector2D(1, 0), 999.0));
	Duel.Arena.Run(5.0);
	TestTrue(TEXT("She lands on her feet"), StateOf(Duel.Fenrir) == EMonsterState::Free && Duel.Fenrir->GetMonsterMovement()->IsMovingOnGround());
	Duel.Golem->Hurt(1000.0);
	TestTrue(TEXT("There is rubble"), City(Duel.Arena).GetPiles().Num() > 0);
	Duel.Golem->SetActorLocation(City(Duel.Arena).GetPiles()[0]->GetActorLocation() + FVector(0, 26.0 * Kaiju::Metre, 30.0 * Kaiju::Metre));
	Duel.Arena.Run(2.0);
	Tap(Duel.Golem, EMonsterMove::Signature);
	Duel.Arena.Run(0.4);
	for (int32 I = City(Duel.Arena).GetPiles().Num() - 1; I >= 0; --I) { City(Duel.Arena).UsePile(*City(Duel.Arena).GetPiles()[I]); }
	Duel.Arena.Run(3.0);
	TestTrue(TEXT("Nothing left to take, nothing given"), StateOf(Duel.Golem) == EMonsterState::Free && Duel.Golem->GetHealth() == 3800.0);
	return true;
}

#endif
