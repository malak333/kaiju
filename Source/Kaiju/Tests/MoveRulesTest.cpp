#include "Misc/AutomationTest.h"
#include "Rules/MonsterRoster.h"

#if WITH_DEV_AUTOMATION_TESTS

namespace
{
	constexpr double Step = 1.0 / 60.0;

	FMonsterMoveInput Sprint(double Degrees = 0.0)
	{
		FMonsterMoveInput Input;
		Input.Stick = FVector2D(FMath::Cos(FMath::DegreesToRadians(Degrees)), FMath::Sin(FMath::DegreesToRadians(Degrees)));
		Input.bSprint = true;
		return Input;
	}

	/** Seconds until Done is true, or 60 if it never is. */
	double TimeUntil(FMonsterMoveState& State, const FMonsterMoveStats& Stats, const FMonsterMoveInput& Input, TFunctionRef<bool()> Done, double Dt = Step)
	{
		double Time = 0.0;
		while (!Done() && Time < 60.0)
		{
			KaijuRules::StepMove(State, Stats, Input, Dt);
			Time += Dt;
		}
		return Time;
	}

	double TimeToStop(const FMonsterMoveStats& Stats, int32 Gear)
	{
		FMonsterMoveState State;
		State.Gear = Gear;
		State.Velocity = FVector2D(Stats.GearSpeeds[Gear], 0.0);
		return TimeUntil(State, Stats, FMonsterMoveInput(), [&] { return State.Velocity.Size() < 0.01; });
	}

	double TimeToTurn(const FMonsterMoveStats& Stats, double Degrees)
	{
		FMonsterMoveState State;
		State.Velocity = FVector2D(Stats.TopSpeed(), 0.0);
		State.Gear = Stats.TopGear();
		return TimeUntil(State, Stats, Sprint(Degrees), [&] { return FMath::Abs(FMath::FindDeltaAngleDegrees(State.Yaw, Degrees)) < 1.0; });
	}
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FKaijuWeightTest, "Kaiju.Rules.Move.Weight", EAutomationTestFlags_ApplicationContextMask | EAutomationTestFlags::ProductFilter)

bool FKaijuWeightTest::RunTest(const FString&)
{
	const FMonsterMoveStats Golem = KaijuRoster::GolemMove();
	const FMonsterMoveStats Fenrir = KaijuRoster::FenrirMove();

	FMonsterMoveState State;
	TestEqual(TEXT("Golem reaches 25 m/s in 2.5 s"), TimeUntil(State, Golem, Sprint(), [&] { return State.Velocity.Size() >= 24.99; }), 2.5, 0.05);
	TestEqual(TEXT("Golem stops in 1.5 s"), TimeToStop(Golem, 0), 1.5, 0.05);
	TestEqual(TEXT("Fenrir stops from first gear in 0.8 s"), TimeToStop(Fenrir, 1), 0.8, 0.05);
	TestTrue(TEXT("Third gear takes longer to stop"), TimeToStop(Fenrir, 3) > TimeToStop(Fenrir, 1) + 0.4);

	TestEqual(TEXT("Golem's turn rate at top speed"), KaijuRules::TurnRate(Golem, 25.0), 60.0, 0.01);
	TestEqual(TEXT("Fenrir's turn rate at top speed"), KaijuRules::TurnRate(Fenrir, 62.0), 120.0, 0.01);
	TestTrue(TEXT("Both turn faster when slow"), KaijuRules::TurnRate(Golem, 5.0) > 60.0 && KaijuRules::TurnRate(Fenrir, 5.0) > 120.0);

	const double GolemTurn = TimeToTurn(Golem, 90.0), FenrirTurn = TimeToTurn(Fenrir, 90.0);
	AddInfo(FString::Printf(TEXT("90 degree turn at top speed: Golem %.2f s, Fenrir %.2f s"), GolemTurn, FenrirTurn));
	TestTrue(TEXT("Golem takes much longer to come round"), GolemTurn > FenrirTurn * 1.7);
	return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FKaijuGearTest, "Kaiju.Rules.Move.Gears", EAutomationTestFlags_ApplicationContextMask | EAutomationTestFlags::ProductFilter)

bool FKaijuGearTest::RunTest(const FString&)
{
	const FMonsterMoveStats Fenrir = KaijuRoster::FenrirMove();

	FMonsterMoveState State;
	const double ToThird = TimeUntil(State, Fenrir, Sprint(), [&] { return State.Gear == 3; });
	const double ToTop = ToThird + TimeUntil(State, Fenrir, Sprint(), [&] { return State.Velocity.Size() >= 61.99; });
	AddInfo(FString::Printf(TEXT("Third gear after %.2f s, 62 m/s after %.2f s"), ToThird, ToTop));
	TestTrue(TEXT("Third gear has to be earned"), ToThird > 2.0 && ToThird < 3.5);
	TestEqual(TEXT("Third gear runs at 62 m/s"), State.Velocity.Size(), 62.0, 0.05);

	FMonsterMoveState Turning = State;
	for (int32 I = 0; I < 12; ++I) { KaijuRules::StepMove(Turning, Fenrir, Sprint(120.0), Step); }
	TestEqual(TEXT("A sharp turn costs one gear"), Turning.Gear, 2);

	FMonsterMoveState Curving = State;
	for (int32 I = 0; I < 60; ++I) { KaijuRules::StepMove(Curving, Fenrir, Sprint(I), Step); }
	TestEqual(TEXT("A wide curve keeps the gear"), Curving.Gear, 3);

	FMonsterMoveState Clambering = State;
	FMonsterMoveInput Rubble = Sprint();
	Rubble.bOnRubble = true;
	KaijuRules::StepMove(Clambering, Fenrir, Rubble, Step);
	TestEqual(TEXT("Rubble costs every gear"), Clambering.Gear, 0);

	FMonsterMoveState Walker;
	FMonsterMoveInput Walk = Sprint();
	Walk.bSprint = false;
	for (int32 I = 0; I < 300; ++I) { KaijuRules::StepMove(Walker, Fenrir, Walk, Step); }
	TestEqual(TEXT("Walking never fills a gear"), Walker.Gear, 0);

	FMonsterMoveState Heavy;
	for (int32 I = 0; I < 600; ++I) { KaijuRules::StepMove(Heavy, KaijuRoster::GolemMove(), Sprint(), Step); }
	TestEqual(TEXT("Golem has no gears"), Heavy.Gear, 0);
	return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FKaijuSwingRuleTest, "Kaiju.Rules.Move.Swing", EAutomationTestFlags_ApplicationContextMask | EAutomationTestFlags::ProductFilter)

bool FKaijuSwingRuleTest::RunTest(const FString&)
{
	// A wall along x = 0 that faces the runner, who comes from the left at full speed with the stick straight into it.
	const FMonsterMoveStats Fenrir = KaijuRoster::FenrirMove();
	const FVector2D Normal(-1.0, 0.0);
	for (const double Rate : { 30.0, 120.0 })
	{
		for (const double Angle : { 90.0, 60.0, 30.0, 10.0 })
		{
			const FVector2D Way = FVector2D(1.0, 0.0).GetRotated(90.0 - Angle);
			FMonsterMoveState State;
			State.Yaw = 90.0 - Angle;
			State.Velocity = Way * Fenrir.TopSpeed();
			State.Gear = Fenrir.TopGear();
			FMonsterMoveInput Input = Sprint();
			Input.bUnchained = true;
			Input.Swing = KaijuRules::AlongWall(Way, FVector2D(0.7, 0.7), Normal);
			double Off = KaijuRules::SwingRoom(Fenrir, Fenrir.TopSpeed(), Way | -Normal), Slowest = 1e9;
			const double Room = Off;
			double Time = 0.0;
			for (; Time < 3.0 && State.Velocity.X > 0.5; Time += 1.0 / Rate)
			{
				KaijuRules::StepMove(State, Fenrir, Input, 1.0 / Rate);
				Off -= State.Velocity.X / Rate;
				Slowest = FMath::Min(Slowest, State.Velocity.Size());
			}
			AddInfo(FString::Printf(TEXT("From %.0f degrees at %.0f frames: %.1f m of room, %.2f s, ends %.1f m off the wall"), Angle, Rate, Room, Time, Off));
			TestTrue(TEXT("Comes round before the wall, and not much earlier"), Off > -1.0 && Off < 3.0);
			TestTrue(TEXT("To the side the stick points to"), State.Velocity.Y > 60.0);
			TestTrue(TEXT("Without losing speed"), Slowest > 61.0);
		}
	}

	const FVector2D Up(0.0, -1.0);
	TestTrue(TEXT("Beside a wall the stick into it means along it"), KaijuRules::StickBesideWall(FVector2D(1.0, 0.0), Up, Normal).Equals(Up, 0.001));
	TestTrue(TEXT("Away from it stays as it is"), KaijuRules::StickBesideWall(FVector2D(-0.5, 0.2), Up, Normal).Equals(FVector2D(-0.5, 0.2)));
	const FVector2D Back = KaijuRules::StickBesideWall(FVector2D(0.6, 0.8), Up, Normal);
	TestTrue(TEXT("Turning back goes round on the open side"), Back.X < -0.5 && Back.Y > 0.7);
	return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FKaijuFrameRateTest, "Kaiju.Rules.Move.FrameRate", EAutomationTestFlags_ApplicationContextMask | EAutomationTestFlags::ProductFilter)

bool FKaijuFrameRateTest::RunTest(const FString&)
{
	for (const FMonsterMoveStats& Stats : { KaijuRoster::GolemMove(), KaijuRoster::FenrirMove() })
	{
		double Distance[2] = {};
		const int32 Rates[2] = { 30, 120 };
		for (int32 R = 0; R < 2; ++R)
		{
			FMonsterMoveState State;
			for (int32 I = 0; I < Rates[R] * 6; ++I)
			{
				KaijuRules::StepMove(State, Stats, Sprint(), 1.0 / Rates[R]);
				Distance[R] += State.Velocity.Size() / Rates[R];
			}
		}
		TestEqual(TEXT("Same ground covered at 30 and 120 frames per second"), Distance[0], Distance[1], Distance[1] * 0.02);
	}
	return true;
}

#endif
