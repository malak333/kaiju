#include "Arena.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "Camera/CameraTypes.h"
#include "Match/KaijuMatchSubsystem.h"
#include "Match/MatchShots.h"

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

KAIJU_WORLD_TEST(FKaijuAfterTheLastBlowTest, "AfterTheLastBlow")
bool FKaijuAfterTheLastBlowTest::RunTest(const FString&)
{
	FMatchArena Arena;
	if (!Arena.Open(*this, FArena::Step))
	{
		return false;
	}
	const FMatchStats& Rules = Arena.Match->GetData().Rules;
	UMonsterMovementComponent* Winner = Arena.Monsters[1]->GetMonsterMovement();
	Arena.Run(Rules.IntroTime + 0.2);
	Arena.Match->SetClock(Rules.FinalFallAt + 1.0);
	Winner->PressMove(EMonsterMove::Heavy);
	Winner->ReleaseMove(EMonsterMove::Heavy);
	Arena.Run(0.1);
	Arena.KnockOut(0);
	// This part is slow.
	Arena.Run(0.5);
	TestTrue(TEXT("It is decided, and she still ends her blow"), Arena.Match->GetWinner() == Arena.Monsters[1] && Arena.State(1) == EMonsterState::Attacking);
	Arena.Run(2.0);
	TestTrue(TEXT("Then she stands"), Arena.State(1) == EMonsterState::Free);
	const FVector Stands = Arena.Monsters[1]->GetFeet();
	bool bStays = true;
	for (int32 I = 0; I < 12; ++I)
	{
		for (const EMonsterMove Move : { EMonsterMove::Travel, EMonsterMove::Light, EMonsterMove::Heavy, EMonsterMove::Signature })
		{
			Winner->PressMove(Move);
			Winner->ReleaseMove(Move);
		}
		Arena.Monsters[1]->AddMovementInput(FVector::ForwardVector);
		Arena.Run(0.1);
		bStays &= Arena.State(1) == EMonsterState::Free;
	}
	TestTrue(TEXT("Whatever is pressed now"), bStays && FVector::Dist(Stands, Arena.Monsters[1]->GetFeet()) < 1.0 * Kaiju::Metre);
	return true;
}

KAIJU_WORLD_TEST(FKaijuKnockoutPictureTest, "KnockoutPicture")
bool FKaijuKnockoutPictureTest::RunTest(const FString&)
{
	// Wherever the winner stands when the other one goes down: nobody's head is cut off, and whoever lies there stays in the picture.
	int32 Seen = 0;
	for (int32 I = 0; I < 22; ++I)
	{
		const int32 Winner = I % 2;
		FArena Arena;
		if (!Arena.Start(*this)) { return false; }
		FVector Beside = FRotator(0.0, I * 22.5, 0.0).Vector() * (34.0 + 8.0 * (I % 3));
		if (I >= 16)
		{
			// A narrow street, into which the camera looks steeply, and the winner somewhere along it.
			for (const double Side : { -1.0, 1.0 }) { Arena.AddBox(FVector(0, 48 * Side, 45), FVector(400, 60, 90), ECC_Building); }
			Beside = FVector(I >= 20 ? -120.0 : I >= 18 ? -80.0 : 50.0, 0, 0);
		}
		const AMonsterCharacter* Both[2] = {};
		AMonsterCharacter* Loser = nullptr;
		for (int32 Kind = 0; Kind < 2; ++Kind)
		{
			AMonsterCharacter* Monster = Arena.Add((EMonsterKind)Kind, Kind == Winner ? Beside : FVector::ZeroVector);
			Loser = Kind == Winner ? Loser : Monster;
			Both[Kind] = Monster;
		}
		Loser->Fall();
		Arena.Run(0.2);
		FMatchShots Shots;
		Shots.Start(*Arena.Wrapper.GetTestWorld(), EMatchView::Knockout, Both, Winner);
		double Before = 0.0, Jerks = 0.0;
		bool bHead = true, bLoser = true;
		for (int32 Step = 0; Step < 60; ++Step)
		{
			Arena.Run(0.1);
			Shots.Advance(0.1);
			FMinimalViewInfo View;
			double Fade = 0.0;
			Shots.Look(View, Fade);
			// 1 is the edge of the picture, to the side and between the bars.
			const auto Place = [&View](const FVector& Point)
			{
				const FVector In = View.Rotation.UnrotateVector(Point - View.Location);
				const double Wide = FMath::Tan(FMath::DegreesToRadians(View.FOV * 0.5));
				return FVector2D(In.Y / In.X / Wide, In.Z / In.X / (Wide / View.AspectRatio * 0.86));
			};
			const AMonsterCharacter& Stands = *Both[Winner];
			const FVector2D Head = Place(Stands.GetFeet() + (Stands.GetActorForwardVector() * Stands.GetData()->Front + FVector(0, 0, Stands.GetData()->Height)) * Kaiju::Metre);
			const FVector2D Lies = Place(Loser->GetFeet() + FVector(0, 0, 3.0 * Kaiju::Metre));
			Seen += FMath::Abs(Head.X) < 0.8 ? 1 : 0;
			bHead &= FMath::Abs(Head.X) > 0.8 || Head.Y < 1.0;
			bLoser &= FMath::Abs(Lies.X) < 0.5 && Lies.Y > -0.8;
			Jerks = Step == 0 ? 0.0 : FMath::Max(Jerks, FMath::Abs(View.Rotation.Pitch - Before));
			Before = View.Rotation.Pitch;
		}
		TestTrue(FString::Printf(TEXT("%d wins at %.0f %.0f: the head is in the picture"), Winner, Beside.X, Beside.Y), bHead);
		TestTrue(TEXT("And so is whoever lies there"), bLoser);
		TestTrue(FString::Printf(TEXT("The picture never jerks, %.2f degrees at most in a tenth of a second"), Jerks), Jerks < 1.0);
	}
	TestTrue(FString::Printf(TEXT("The winner was in the picture often enough to tell, %d times"), Seen), Seen > 200);
	return true;
}

#endif
