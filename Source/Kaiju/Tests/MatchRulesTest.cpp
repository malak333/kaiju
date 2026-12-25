#include "Misc/AutomationTest.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "Camera/CameraRules.h"
#include "Rules/MatchRules.h"

#define KAIJU_RULES_TEST(Class, Name) IMPLEMENT_SIMPLE_AUTOMATION_TEST(Class, "Kaiju.Rules." Name, EAutomationTestFlags_ApplicationContextMask | EAutomationTestFlags::ProductFilter)

namespace
{
	/** A match without monsters: they are nothing but health. */
	struct FTrial
	{
		FMatchStats Stats;
		FMatch Match;
		double Health[2] = { 1.0, 1.0 };
		TArray<FMatchNews> All;
		double Dt = 1.0 / 60.0;

		FTrial() { Match.Begin(Stats, All); }

		void Run(double Seconds)
		{
			for (int32 I = FMath::RoundToInt(Seconds / Dt); I > 0; --I)
			{
				TArray<FMatchNews> News;
				const bool Empty[2] = { Health[0] <= 0.0, Health[1] <= 0.0 };
				Match.Advance(Stats, Empty, Dt, News);
				for (const FMatchNews& One : News)
				{
					if (One.What == EMatchEvent::Rises)
					{
						Health[One.Who] = One.HealthShare;
					}
				}
				All += News;
			}
		}

		void RunTo(double Clock) { Run(Clock - Match.Clock + (Match.Phase == EMatchPhase::Intro ? Stats.IntroTime - Match.Time : 0.0)); }
		int32 Count(EMatchEvent What) const { return All.FilterByPredicate([What](const FMatchNews& One) { return One.What == What; }).Num(); }
	};
}

KAIJU_RULES_TEST(FMatchClockTest, "MatchClock")
bool FMatchClockTest::RunTest(const FString&)
{
	for (const double Dt : { 1.0 / 30.0, 1.0 / 120.0 })
	{
		FTrial Trial;
		Trial.Dt = Dt;
		Trial.Run(Trial.Stats.IntroTime - 0.2);
		TestEqual(TEXT("The clock waits for the intro"), Trial.Match.Clock, 0.0);
		Trial.RunTo(74.0);
		TestEqual(TEXT("No storm warning yet"), Trial.Count(EMatchEvent::StormWarning), 0);
		Trial.RunTo(76.0);
		TestEqual(TEXT("Storm warning at 1:15"), Trial.Count(EMatchEvent::StormWarning), 1);
		Trial.RunTo(212.0);
		TestFalse(TEXT("Not final before 3:33"), Trial.Match.IsFinal(Trial.Stats));
		Trial.RunTo(214.0);
		TestTrue(TEXT("Final from 3:33 on"), Trial.Match.IsFinal(Trial.Stats));
		TestEqual(TEXT("The final fall is told once"), Trial.Count(EMatchEvent::FinalFall), 1);
		TestEqual(TEXT("Nobody fell"), Trial.Count(EMatchEvent::Falls), 0);
	}
	return true;
}

KAIJU_RULES_TEST(FStormTest, "Storm")
bool FStormTest::RunTest(const FString&)
{
	const FMatchStats Stats;
	TestEqual(TEXT("Clear at the start"), Stats.Storm(0.0), 0.0);
	TestEqual(TEXT("Full at 3:33"), Stats.Storm(213.0), 1.0, 1e-6);
	TestEqual(TEXT("And after it"), Stats.Storm(500.0), 1.0, 1e-6);
	double Last = 0.0;
	for (double Clock = 1.0; Clock < 213.0; Clock += 1.0)
	{
		const double Now = Stats.Storm(Clock);
		TestTrue(TEXT("It only ever gets darker, and never at once"), Now > Last && Now - Last < 0.02);
		Last = Now;
	}
	return true;
}

KAIJU_RULES_TEST(FEarlyFallTest, "EarlyFalls")
bool FEarlyFallTest::RunTest(const FString&)
{
	FTrial Trial;
	Trial.RunTo(60.0);
	Trial.Health[1] = 0.0;
	Trial.Run(0.1);
	TestEqual(TEXT("She falls"), Trial.Count(EMatchEvent::Falls), 1);
	Trial.Run(2.7);
	TestEqual(TEXT("And lies there"), Trial.Count(EMatchEvent::Rises), 0);
	Trial.Run(0.4);
	TestEqual(TEXT("And rises after three seconds"), Trial.Count(EMatchEvent::Rises), 1);
	TestEqual(TEXT("With a quarter"), Trial.Health[1], 0.25);
	Trial.Run(5.0);
	Trial.Health[1] = 0.0;
	Trial.Run(3.2);
	TestEqual(TEXT("The second time, too"), Trial.Health[1], 0.25);
	TestTrue(TEXT("The match goes on"), Trial.Match.Phase == EMatchPhase::Fight);

	// Down when the bell rings: she still gets up, because she fell before it.
	Trial.RunTo(212.0);
	Trial.Health[1] = 0.0;
	Trial.Run(4.0);
	TestEqual(TEXT("Up again after 3:33"), Trial.Count(EMatchEvent::Rises), 3);
	Trial.Health[1] = 0.0;
	Trial.Run(0.3);
	TestTrue(TEXT("But not again"), Trial.Match.Phase == EMatchPhase::Over);
	TestEqual(TEXT("Golem wins"), Trial.Match.Winner, 0);
	TestEqual(TEXT("Three early falls"), Trial.Match.Fighters[1].Falls.Num(), 3);
	Trial.Run(Trial.Stats.ResultAfter + 0.1);
	TestTrue(TEXT("Then the result"), Trial.Match.Phase == EMatchPhase::Result);
	return true;
}

KAIJU_RULES_TEST(FDoubleKnockoutTest, "DoubleKnockout")
bool FDoubleKnockoutTest::RunTest(const FString&)
{
	{
		FTrial Trial;
		Trial.RunTo(100.0);
		Trial.Health[0] = Trial.Health[1] = 0.0;
		Trial.Run(3.3);
		TestEqual(TEXT("Before 3:33 both rise"), Trial.Count(EMatchEvent::Rises), 2);
		TestTrue(TEXT("And fight on"), Trial.Match.Phase == EMatchPhase::Fight);
	}
	const auto Late = [this](double GolemLost, double FenrirLost, double Between)
	{
		FTrial Trial;
		Trial.RunTo(220.0);
		Trial.Match.Fighters[0].Suffered = GolemLost;
		Trial.Match.Fighters[1].Suffered = FenrirLost;
		Trial.Health[0] = 0.0;
		Trial.Run(Between);
		Trial.Health[1] = 0.0;
		Trial.Run(0.5);
		TestTrue(TEXT("Over"), Trial.Match.Phase == EMatchPhase::Over);
		TestEqual(TEXT("Decided once"), Trial.Count(EMatchEvent::Decided), 1);
		return Trial.Match;
	};
	TestEqual(TEXT("After 3:33 whoever lost less health wins"), Late(5000.0, 4000.0, 0.0).Winner, 1);
	TestEqual(TEXT("Even a moment apart"), Late(4000.0, 5000.0, 0.06).Winner, 0);
	TestTrue(TEXT("It is still a double knockout"), Late(4000.0, 5000.0, 0.06).bDoubleKnockout);
	TestEqual(TEXT("Even is a draw"), Late(4000.0, 4000.5, 0.0).Winner, (int32)INDEX_NONE);
	TestEqual(TEXT("Any later, and the first one down has lost"), Late(1000.0, 4000.0, 0.2).Winner, 1);
	return true;
}

KAIJU_RULES_TEST(FLockOnTest, "LockOn")
bool FLockOnTest::RunTest(const FString&)
{
	const FLockOnStats Stats;
	const auto Settle = [&](double Yaw, const FVector2D& Rival, double Seconds, double Dt, double Untouched = 10.0)
	{
		for (int32 I = FMath::RoundToInt(Seconds / Dt); I > 0; --I)
		{
			Yaw = KaijuCamera::LockOn(Stats, Yaw, Rival, 80.0, Untouched, false, Dt);
		}
		return Yaw;
	};
	const FVector2D Behind(-120.0, 5.0);
	const double Yaw = Settle(0.0, Behind, 5.0, 1.0 / 60.0);
	const double Off = FMath::FindDeltaAngleDegrees(Yaw, FMath::RadiansToDegrees(FMath::Atan2(Behind.Y, Behind.X)));
	TestTrue(TEXT("It turns round to a rival behind"), FMath::Abs(Off) < 45.0);
	const FVector2D Seen = Behind.GetRotated(-Yaw) + FVector2D(80.0, 0.0);
	TestTrue(TEXT("Who is then in the picture"), Seen.X > 0.0 && FMath::RadiansToDegrees(FMath::Atan2(FMath::Abs(Seen.Y), Seen.X)) < 25.0);
	TestEqual(TEXT("The same at 30 and 120 frames"), Settle(0.0, Behind, 1.0, 1.0 / 30.0), Settle(0.0, Behind, 1.0, 1.0 / 120.0), 1.5);
	TestEqual(TEXT("It leaves the stick alone"), Settle(0.0, Behind, 1.0, 1.0 / 60.0, 0.1), 0.0);
	TestEqual(TEXT("And two that stand in each other's way"), Settle(0.0, FVector2D(-4.0, 1.0), 1.0, 1.0 / 60.0), 0.0);
	double Fastest = 0.0;
	double Now = 0.0;
	for (int32 I = 0; I < 240; ++I)
	{
		// A rival who flies past overhead
		const double Next = KaijuCamera::LockOn(Stats, Now, FVector2D(60.0 - I, 4.0), 80.0, 10.0, true, 1.0 / 60.0);
		Fastest = FMath::Max(Fastest, FMath::Abs(Next - Now) * 60.0);
		Now = Next;
	}
	TestEqual(TEXT("Straight ahead leads to the rival, not past it"), KaijuCamera::Ahead(Stats, -20.0, FVector2D(100.0, 0.0), 10.0), 0.0, 0.01);
	TestEqual(TEXT("But where the player looks, if they just did"), KaijuCamera::Ahead(Stats, -20.0, FVector2D(100.0, 0.0), 0.1), -20.0, 0.01);
	TestEqual(TEXT("And past someone right here"), KaijuCamera::Ahead(Stats, -20.0, FVector2D(4.0, 0.0), 10.0), -20.0, 0.01);
	TestTrue(TEXT("It never swings wildly"), Fastest <= Stats.FastestTurn + 0.1);

	FMonsterCameraStats Camera;
	const auto Tilt = [&](double Pitch, double Seconds, double Dt, double Untouched)
	{
		for (int32 I = FMath::RoundToInt(Seconds / Dt); I > 0; --I)
		{
			Pitch = KaijuCamera::Level(Camera, Pitch, Untouched, Dt);
		}
		return Pitch;
	};
	TestEqual(TEXT("A look at the sky comes back to the rival"), Tilt(Camera.PitchMax, 4.0, 1.0 / 60.0, 10.0), (double)Camera.RestPitch + Stats.LookUp, 0.1);
	TestEqual(TEXT("And so does one at the street"), Tilt(Camera.PitchMin, 4.0, 1.0 / 60.0, 10.0), (double)Camera.RestPitch - Stats.LookDown, 0.1);
	TestEqual(TEXT("As quickly at 30 as at 120 frames"), Tilt(Camera.PitchMax, 0.5, 1.0 / 30.0, 10.0), Tilt(Camera.PitchMax, 0.5, 1.0 / 120.0, 10.0), 0.01);
	TestEqual(TEXT("Not while the player looks there"), Tilt(Camera.PitchMax, 1.0, 1.0 / 60.0, 0.1), (double)Camera.PitchMax);
	TestEqual(TEXT("A small tilt is the player's own"), Tilt(Camera.RestPitch - 10.0, 4.0, 1.0 / 60.0, 10.0), Camera.RestPitch - 10.0, 0.001);
	for (const double Pitch : { (double)Camera.RestPitch - Stats.LookDown, (double)Camera.RestPitch + Stats.LookUp })
	{
		// A rival as tall as a house, seen from behind the own monster, against half the height of the picture
		const FVector From = KaijuCamera::Offset(Camera, 0.0, Pitch, Camera.FieldOfView);
		const double Half = FMath::RadiansToDegrees(FMath::Atan(FMath::Tan(FMath::DegreesToRadians(Camera.FieldOfView * 0.5)) * 9.0 / 16.0));
		for (const double Distance : { 40.0, 100.0, 350.0 })
		{
			const double Middle = (FVector(Distance, 0.0, 20.0) - From).Rotation().Pitch - Pitch;
			TestTrue(FString::Printf(TEXT("%.0f m away and tilted to %.0f, the rival is %.0f of %.0f degrees off the middle"), Distance, Pitch, Middle, Half), FMath::Abs(Middle) < Half * 0.75);
		}
	}
	TestEqual(TEXT("A full screen is what the numbers are meant for"), KaijuCamera::Fit(Camera, 16.0 / 9.0).Distance, Camera.Distance, 0.01f);
	TestEqual(TEXT("A wider one keeps the monster as big"), KaijuCamera::Fit(Camera, 21.0 / 9.0).FieldOfView, Camera.FieldOfView, 0.01f);
	for (const double Aside : { 17.0, 23.0 })
	{
		Camera.LockOn.Aside = Aside;
		const FMonsterCameraStats Half = KaijuCamera::Fit(Camera, 8.0 / 9.0);
		TestTrue(TEXT("Half a screen still shows what is beside a monster"), Half.FieldOfView > 50.0);
		for (const double Distance : { 30.0, 80.0, 350.0 })
		{
			double View = 0.0;
			for (int32 I = 0; I < 300; ++I)
			{
				View = KaijuCamera::LockOn(Half.LockOn, View, FVector2D(Distance, 0.0), Half.Distance, 10.0, false, 1.0 / 60.0);
			}
			const FVector2D From = FVector2D(Distance, 0.0).GetRotated(-View) + FVector2D(Half.Distance, 0.0);
			const double At = FMath::RadiansToDegrees(FMath::Atan2(FMath::Abs(From.Y), From.X));
			TestTrue(TEXT("And the rival well inside it"), At > Half.LockOn.Aside * 0.4 && At < Half.FieldOfView * 0.5 * 0.7);
		}
	}
	return true;
}

#endif
