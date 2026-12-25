#include "Arena.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "Match/KaijuMatchSubsystem.h"

using namespace KaijuTest;

namespace
{
	/** A match between two real monsters that only fight when a test says so. */
	struct FMatchArena : FArena
	{
		AMonsterCharacter* Monsters[2] = {};
		UKaijuMatchSubsystem* Match = nullptr;
		TArray<EMatchEvent> Heard;

		bool Open(FAutomationTestBase& Test, float InFrame)
		{
			Frame = InFrame;
			if (!Start(Test))
			{
				return false;
			}
			Match = Wrapper.GetTestWorld()->GetSubsystem<UKaijuMatchSubsystem>();
			for (const EMonsterKind Kind : { EMonsterKind::Golem, EMonsterKind::Fenrir })
			{
				Monsters[(int32)Kind] = Add(Kind, FVector(Kind == EMonsterKind::Golem ? -100.0 : 100.0, 0.0, 0.0));
				Match->SetMonster(Kind, Monsters[(int32)Kind]);
			}
			Match->OnMatchEvent.AddLambda([this](EMatchEvent What, const AMonsterCharacter*) { Heard.Add(What); });
			Match->Begin();
			return true;
		}

		int32 Count(EMatchEvent What) const { return Heard.FilterByPredicate([What](EMatchEvent One) { return One == What; }).Num(); }
		EMonsterState State(int32 I) const { return Monsters[I]->GetMonsterMovement()->GetFight().State; }
		void KnockOut(int32 I) { Monsters[I]->Hurt(100000.0); }
	};
}

KAIJU_WORLD_TEST(FKaijuWholeMatchTest, "WholeMatch")
bool FKaijuWholeMatchTest::RunTest(const FString&)
{
	for (const float Frame : { 1.f / 30.f, 1.f / 120.f })
	{
		FMatchArena Arena;
		if (!Arena.Open(*this, Frame))
		{
			return false;
		}
		const FMatchStats& Rules = Arena.Match->GetData().Rules;
		UMonsterMovementComponent* Golem = Arena.Monsters[0]->GetMonsterMovement();

		Arena.Run(Rules.IntroTime - 0.3);
		Golem->PressMove(EMonsterMove::Light);
		Golem->ReleaseMove(EMonsterMove::Light);
		Arena.Run(0.1);
		TestTrue(TEXT("Nobody strikes during the intro"), Arena.State(0) == EMonsterState::Free && Arena.Match->GetClock() == 0.0);
		Arena.Run(1.0);
		TestEqual(TEXT("The fight starts by itself"), Arena.Count(EMatchEvent::FightStarts), 1);
		Golem->PressMove(EMonsterMove::Light);
		Golem->ReleaseMove(EMonsterMove::Light);
		Arena.Run(0.1);
		TestTrue(TEXT("And now he may strike"), Arena.State(0) == EMonsterState::Attacking);

		Arena.KnockOut(1);
		Arena.Run(0.2);
		TestTrue(TEXT("Without health she falls"), Arena.State(1) == EMonsterState::Fallen);
		Arena.Run(Rules.LieTime + 0.2);
		TestTrue(TEXT("And rises, angry"), Arena.Count(EMatchEvent::Rises) == 1 && Arena.Monsters[1]->IsEnraged());
		TestEqual(TEXT("With a quarter of her health"), Arena.Monsters[1]->GetHealthShare(), 0.25, 0.001);
		TestEqual(TEXT("And he may use his ultimate"), Arena.Monsters[0]->GetUltimate(), 1.0, 0.001);
		Arena.Run(3.0);
		TestTrue(TEXT("She fights on"), Arena.State(1) == EMonsterState::Free);

		// Both at once, after the bell. She has lost a full bar and a quarter, he only his own, although that is more points.
		Arena.Match->SetClock(Rules.FinalFallAt - 0.1);
		Arena.Run(0.3);
		TestEqual(TEXT("The bell rings"), Arena.Count(EMatchEvent::FinalFall), 1);
		Arena.KnockOut(0);
		Arena.KnockOut(1);
		Arena.Run(0.3);
		TestTrue(TEXT("Both are down"), Arena.State(0) == EMonsterState::Fallen && Arena.State(1) == EMonsterState::Fallen && Arena.Match->GetMatch().bDoubleKnockout);
		TestTrue(TEXT("Whoever lost the smaller share wins"), Arena.Match->GetWinner() == Arena.Monsters[0]);
		// The first moment of it is slow, and the result waits in the player's time.
		Arena.Run(Rules.ResultAfter + 0.3);
		TestTrue(TEXT("Then comes the result"), Arena.Match->GetMatch().Phase == EMatchPhase::Result);
		TestEqual(TEXT("At the usual speed again"), Arena.Wrapper.GetTestWorld()->GetWorldSettings()->TimeDilation, 1.f);
		Arena.Run(5.0);
		TestTrue(TEXT("And nobody rises after it"), Arena.Count(EMatchEvent::Rises) == 1 && Arena.State(0) == EMonsterState::Fallen);
	}
	return true;
}

KAIJU_WORLD_TEST(FKaijuEvenMatchTest, "EvenMatch")
bool FKaijuEvenMatchTest::RunTest(const FString&)
{
	FMatchArena Arena;
	if (!Arena.Open(*this, FArena::Step))
	{
		return false;
	}
	const FMatchStats& Rules = Arena.Match->GetData().Rules;
	Arena.Run(Rules.IntroTime + 0.2);
	Arena.Match->SetClock(Rules.FinalFallAt + 1.0);
	Arena.KnockOut(0);
	Arena.KnockOut(1);
	Arena.Run(0.5);
	TestTrue(TEXT("One full bar each is a draw"), Arena.Match->GetMatch().bDoubleKnockout && !Arena.Match->GetWinner());
	Arena.Run(Rules.ResultAfter + 0.3);
	TestTrue(TEXT("Which has a result, too"), Arena.Match->GetMatch().Phase == EMatchPhase::Result);

	// A level that closes takes its monsters away one after the other.
	Arena.Monsters[1]->Destroy();
	Arena.Run(0.2);
	Arena.Monsters[0]->Destroy();
	Arena.Run(0.2);
	return true;
}

#endif
