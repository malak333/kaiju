#include "Tests/CityArena.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "Effects/KaijuEffects.h"
#include "Match/KaijuMatchSubsystem.h"

using namespace KaijuTest;

KAIJU_WORLD_TEST(FKaijuBeatenTest, "Lying.Beaten")

bool FKaijuBeatenTest::RunTest(const FString&)
{
	// Thrown by the last blow, or struck down in the middle of a leap: it flies on, and lies where it comes to rest.
	for (const EMonsterKind Kind : { EMonsterKind::Golem, EMonsterKind::Fenrir })
	{
		for (const bool bThrown : { true, false })
		{
			for (const float Frame : { 1.f / 60.f, 1.f / 20.f })
			{
				FArena Arena;
				if (!Arena.Start(*this)) { return false; }
				Arena.Frame = Frame;
				AMonsterCharacter* Monster = Arena.Add(Kind);
				UMonsterMovementComponent* Legs = Monster->GetMonsterMovement();
				int32 Lands = 0;
				Arena.Wrapper.GetTestWorld()->GetSubsystem<UKaijuEffects>()->OnDown.AddLambda([&](const AMonsterCharacter&, const FVector&, double) { ++Lands; });
				if (bThrown)
				{
					Throw(Monster, FVector(-30, 0, 18));
				}
				else
				{
					Legs->SetMovementMode(MOVE_Falling);
					Legs->Velocity = FVector(30, 0, 18) * Kaiju::Metre;
				}
				Monster->Hurt(1e6);
				Monster->Fall();
				double High = 0.0, Lying = 0.0;
				bool bRose = false;
				Arena.Run(7.0, [&]
				{
					const EMonsterState State = Legs->GetFight().State;
					const double Up = Monster->GetFeet().Z / Kaiju::Metre;
					High = FMath::Max(High, Up);
					Lying = State == EMonsterState::Fallen ? FMath::Max(Lying, Up) : Lying;
					bRose |= State == EMonsterState::GettingUp || State == EMonsterState::Free;
				});
				const double Far = FMath::Abs(Monster->GetFeet().X) / Kaiju::Metre;
				AddInfo(FString::Printf(TEXT("%s %s: up to %.0f m high, %.0f m far, comes down %d times"), Kind == EMonsterKind::Golem ? TEXT("Golem") : TEXT("Fenrir"), bThrown ? TEXT("thrown") : TEXT("in a leap"), High, Far, Lands));
				TestTrue(TEXT("The last blow throws it as far as any other"), High > 3.0 && Far > 25.0);
				TestTrue(TEXT("Nobody lies in the air"), Lying < 0.5);
				TestTrue(TEXT("And nobody gets up again"), !bRose && Legs->GetFight().State == EMonsterState::Fallen);
				// She lands on her feet, and then they give way.
				TestEqual(TEXT("The street shakes when it comes down"), Lands, Kind == EMonsterKind::Golem ? 1 : 2);
				TestFalse(TEXT("No tower holds it there any longer"), Legs->GetFight().bBeaten && Legs->Pin(FVector2D(1, 0)));
				Monster->Rise(0.25);
				Arena.Run(2.5);
				TestTrue(TEXT("Until it may"), Legs->GetFight().State == EMonsterState::Free);
			}
		}
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuGivesWayTest, "Lying.GivesWay")

bool FKaijuGivesWayTest::RunTest(const FString&)
{
	// She always lands on her feet. Beaten, she must not stand there as if nothing had happened, least of all while she slides out of a house.
	for (const bool bHouse : { false, true })
	{
		for (const float Frame : { 1.f / 120.f, 1.f / 30.f })
		{
			FArena Arena;
			if (!Arena.Start(*this)) { return false; }
			Arena.Frame = Frame;
			AMonsterCharacter* Fenrir = Arena.Add(EMonsterKind::Fenrir);
			if (bHouse) { Put(Arena, EBuildingClass::Medium, FVector(70, 0, 0)); }
			TArray<double> Downs;
			double Now = 0.0;
			Arena.Wrapper.GetTestWorld()->GetSubsystem<UKaijuEffects>()->OnDown.AddLambda([&](const AMonsterCharacter&, const FVector&, double) { Downs.Add(Now); });
			Throw(Fenrir, FVector(46, 0, 19));
			Fenrir->Hurt(1e6);
			Fenrir->Fall();
			Arena.Run(7.0, [&] { Now += Frame; });
			if (TestEqual(TEXT("She lands, and then goes over"), Downs.Num(), 2))
			{
				AddInfo(FString::Printf(TEXT("%s: goes over %.2f s after she has landed"), bHouse ? TEXT("In a house") : TEXT("In the street"), Downs[1] - Downs[0]));
				TestTrue(TEXT("Her legs hold her for no longer than a moment, however far she slides"), Downs[1] - Downs[0] > 0.2 && Downs[1] - Downs[0] < 0.5);
			}
		}
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuThrownOutTest, "ThrownOut")

bool FKaijuThrownOutTest::RunTest(const FString&)
{
	FArena Arena;
	if (!Arena.Start(*this)) { return false; }
	UKaijuMatchSubsystem* Match = Arena.Wrapper.GetTestWorld()->GetSubsystem<UKaijuMatchSubsystem>();
	AMonsterCharacter* Golem = Arena.Add(EMonsterKind::Golem, FVector(-100, 0, 0));
	AMonsterCharacter* Fenrir = Arena.Add(EMonsterKind::Fenrir, FVector(100, 0, 0));
	Match->SetMonster(EMonsterKind::Golem, Golem);
	Match->SetMonster(EMonsterKind::Fenrir, Fenrir);
	Match->Begin();
	const FMatchStats& Rules = Match->GetData().Rules;
	const auto State = [&] { return Fenrir->GetMonsterMovement()->GetFight().State; };
	Arena.Run(Rules.IntroTime + 0.2);

	double Rests = 0.0;
	const auto Rest = [&] { Rests += State() == EMonsterState::Fallen ? Arena.Frame : 0.0; };
	Throw(Fenrir, FVector(45, 0, 24));
	Fenrir->Hurt(1e6);
	const double Falls = Arena.TimeUntil([&] { return Fenrir->GetHealth() > 0.0; }, Rest);
	AddInfo(FString::Printf(TEXT("Rises %.1f s after the blow, and has lain still for %.1f of them"), Falls, Rests));
	TestTrue(TEXT("Thrown by her first fall she lies there for a moment before she rises"), Falls >= Rules.LieTime - 0.1 && Falls < Rules.LieTime + 3.0 && Rests > Rules.RestTime - 0.1);
	Arena.Run(3.0);
	TestTrue(TEXT("And then fights on"), State() == EMonsterState::Free);

	Match->SetClock(Rules.FinalFallAt + 1.0);
	Arena.Run(0.1);
	Rests = 0.0;
	Throw(Fenrir, FVector(45, 0, 24));
	Fenrir->Hurt(1e6);
	Arena.TimeUntil([&] { return Match->GetMatch().Phase == EMatchPhase::Result; }, Rest);
	TestTrue(TEXT("The result doesn't cover her while she is still in the air"), Match->GetWinner() == Golem && Rests > Rules.RestTime - 0.1);
	return true;
}

#endif
