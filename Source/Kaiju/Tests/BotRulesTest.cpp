#include "Misc/AutomationTest.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "Bot/BotRules.h"

#define KAIJU_RULES_TEST(Class, Name) IMPLEMENT_SIMPLE_AUTOMATION_TEST(Class, "Kaiju.Rules." Name, EAutomationTestFlags_ApplicationContextMask | EAutomationTestFlags::ProductFilter)

namespace
{
	/** Someone who takes every chance, so a test doesn't have to be lucky. */
	FBotSkill Perfect()
	{
		FBotSkill Skill;
		Skill.Bold = Skill.Answers = Skill.Dodges = Skill.Cunning = 1.f;
		Skill.Rest = 0.f;
		Skill.Misjudges = 0.f;
		return Skill;
	}

	/** Thinks about a scene that doesn't change, and says which buttons went down meanwhile. */
	uint8 Watch(FBotMind& Mind, const FBotSkill& Skill, const FBotSight& Sight, bool bGolem, double Seconds, FBotOrders* Last = nullptr)
	{
		uint8 Buttons = 0;
		for (double Time = 0.0; Time < Seconds; Time += KaijuBot::ThinkStep)
		{
			const FBotOrders Orders = KaijuBot::Think(Skill, Mind, Sight, bGolem);
			Buttons |= Orders.Buttons;
			if (Last)
			{
				*Last = Orders;
			}
		}
		return Buttons;
	}

	bool Pressed(uint8 Buttons, EMonsterMove Move) { return (Buttons & (1 << (int32)Move)) != 0; }
}

KAIJU_RULES_TEST(FBotGolemTest, "BotGolem")
bool FBotGolemTest::RunTest(const FString&)
{
	const FBotSkill Skill = Perfect();
	FBotSight Sight;
	Sight.RivalReach.Radius = 12.0;
	Sight.Rival.At = FVector2D(200.0, 0.0);
	{
		FBotMind Mind;
		FBotOrders Orders;
		const uint8 Buttons = Watch(Mind, Skill, Sight, true, 0.5, &Orders);
		TestTrue(TEXT("He walks at her"), Orders.Goal.IsSet() && Orders.Goal->X > 100.0 && Orders.bSprint);
		TestFalse(TEXT("And hits nothing on the way"), Pressed(Buttons, EMonsterMove::Light) || Pressed(Buttons, EMonsterMove::Heavy));
	}
	Sight.Rival.At = FVector2D(36.0, 0.0);
	{
		FBotMind Mind;
		const uint8 Buttons = Watch(Mind, Skill, Sight, true, 2.0);
		TestTrue(TEXT("In reach he hits her"), Pressed(Buttons, EMonsterMove::Light) || Pressed(Buttons, EMonsterMove::Heavy) || Pressed(Buttons, EMonsterMove::Grab));
	}
	{
		// She comes at him faster than he could swing.
		FBotMind Mind;
		FBotSight Ram = Sight;
		Ram.Rival.At = FVector2D(60.0, 0.0);
		Ram.Rival.Velocity = FVector2D(-60.0, 0.0);
		Ram.Rival.Yaw = 180.0;
		TestTrue(TEXT("He braces for a ram"), Pressed(Watch(Mind, Skill, Ram, true, 0.1), EMonsterMove::Guard));
		Ram.Me.Yaw = 180.0;
		FBotMind Turned;
		TestFalse(TEXT("But not with his back to it"), Pressed(Watch(Turned, Skill, Ram, true, 0.1), EMonsterMove::Guard));
	}
	{
		FBotMind Mind;
		FBotSight Hurt = Sight;
		Hurt.Me.Health = 0.4;
		Hurt.Rival.At = FVector2D(200.0, 0.0);
		Hurt.Pile = FVector2D(0.0, 80.0);
		FBotOrders Orders;
		Watch(Mind, Skill, Hurt, true, 0.3, &Orders);
		TestTrue(TEXT("Hurt, and she is far: to the rubble"), Orders.Goal.IsSet() && Orders.Goal->Equals(*Hurt.Pile));
		Hurt.Pile = FVector2D(0.0, 10.0);
		TestTrue(TEXT("And eats it"), Pressed(Watch(Mind, Skill, Hurt, true, 0.5), EMonsterMove::Signature));
	}
	{
		FBotMind Mind;
		FBotSight Wall = Sight;
		Wall.Rival.At = FVector2D(55.0, 0.0);
		Wall.Hammer = FVector2D(12.0, 0.0);
		TestTrue(TEXT("A building that would fall on her is a weapon"), Pressed(Watch(Mind, Skill, Wall, true, 3.0), EMonsterMove::Heavy));
	}
	return true;
}

KAIJU_RULES_TEST(FBotFenrirTest, "BotFenrir")
bool FBotFenrirTest::RunTest(const FString&)
{
	const FBotSkill Skill = Perfect();
	FBotSight Sight;
	Sight.MyReach = { 38.0, 37.0, 40.0, 0.4, 38.0, 88.0 };
	Sight.MyReach.Radius = 12.0;
	Sight.Me.Gear = 2;
	Sight.Me.Velocity = FVector2D(50.0, 0.0);
	{
		FBotMind Mind;
		Sight.Rival.At = FVector2D(75.0, 0.0);
		const uint8 Buttons = Watch(Mind, Skill, Sight, false, 1.0);
		TestTrue(TEXT("Fast and lined up, she attacks with her whole body"), Pressed(Buttons, EMonsterMove::Heavy) || Pressed(Buttons, EMonsterMove::Signature));
	}
	{
		// He swings at her, and she is right in front of him.
		FBotMind Mind;
		FBotSight Swing = Sight;
		Swing.Me.Velocity = FVector2D::ZeroVector;
		Swing.Rival.At = FVector2D(35.0, 0.0);
		Swing.Rival.Yaw = 180.0;
		Swing.Rival.State = EMonsterState::Attacking;
		Swing.Rival.bBusy = Swing.Rival.bHeavy = true;
		Swing.Rival.ToBlow = 0.3;
		FBotOrders Orders;
		const uint8 Buttons = Watch(Mind, Skill, Swing, false, 0.1, &Orders);
		TestTrue(TEXT("She hops out of it"), Pressed(Buttons, EMonsterMove::Guard));
		TestTrue(TEXT("And away from him"), Orders.Goal.IsSet() && Orders.Goal->X < -30.0);
	}
	{
		// Her ram has just thrown her at him, and she isn't on her feet yet.
		FBotMind Mind;
		Mind.Plan = EBotPlan::Bite;
		FBotSight Ram = Sight;
		Ram.Me.Velocity = FVector2D::ZeroVector;
		Ram.Me.State = EMonsterState::Attacking;
		Ram.Me.bBusy = Ram.Me.bHeavy = true;
		Ram.Rival.At = FVector2D(35.0, 0.0);
		TestEqual(TEXT("She begins nothing that would have to wait"), (int32)Watch(Mind, Skill, Ram, false, 1.0), 0);
		Ram.Me.State = EMonsterState::Free;
		Ram.Me.bBusy = Ram.Me.bHeavy = false;
		const uint8 Buttons = Watch(Mind, Skill, Ram, false, 0.5);
		TestTrue(TEXT("And then she does"), Pressed(Buttons, EMonsterMove::Light) || Pressed(Buttons, EMonsterMove::Grab));
	}
	{
		// She goes for his shoulder.
		FBotMind Mind;
		Mind.Plan = EBotPlan::Bite;
		Mind.Bites = 3;
		FBotSight Bite = Sight;
		Bite.Me.Velocity = FVector2D::ZeroVector;
		Bite.Me.State = EMonsterState::Attacking;
		Bite.Me.bBusy = Bite.Me.bHeavy = true;
		Bite.Me.Doing = EMoveKind::Drag;
		Bite.Me.ToBlow = 0.3;
		Bite.Rival.At = FVector2D(35.0, 0.0);
		FBotOrders Orders;
		Watch(Mind, Skill, Bite, false, 0.3, &Orders);
		TestTrue(TEXT("She stays turned to him until her jaws have closed"), Orders.Goal.IsSet() && Orders.Goal->X > 30.0);
		Bite.Me.ToBlow = 0.0;
		Watch(Mind, Skill, Bite, false, 0.1, &Orders);
		TestTrue(TEXT("And then takes him along, past where he stood"), Orders.Goal.IsSet() && Orders.Goal->X > 60.0);
	}
	{
		FBotMind Mind;
		FBotSight Far = Sight;
		Far.Rival.At = FVector2D(30.0, 0.0);
		Far.Rival.State = EMonsterState::Fallen;
		Far.RunUp = FVector2D(-90.0, 0.0);
		FBotOrders Orders;
		const uint8 Buttons = Watch(Mind, Skill, Far, false, 1.0, &Orders);
		TestTrue(TEXT("She doesn't touch him while he is down"), Buttons == 0 && Orders.Goal.IsSet() && Orders.Goal->X < 0.0);
	}
	return true;
}

KAIJU_RULES_TEST(FBotSurvivesTest, "BotSurvives")
bool FBotSurvivesTest::RunTest(const FString&)
{
	FBotSkill Skill = Perfect();
	FBotSight Sight;
	Sight.Rival.At = FVector2D(60.0, 0.0);
	Sight.DangerId = 7;
	Sight.DangerIn = 2.0;
	Sight.WayOut = FVector2D(0.0, 1.0);
	for (const bool bGolem : { true, false })
	{
		FBotMind Mind;
		FBotOrders Orders;
		Watch(Mind, Skill, Sight, bGolem, 0.1, &Orders);
		TestTrue(TEXT("Out from under a falling building, the short way"), Orders.Goal.IsSet() && Orders.Goal->Y > 20.0 && Orders.bSprint);

		FBotSkill Careless = Skill;
		Careless.Dodges = 0.f;
		FBotMind Other;
		Watch(Other, Careless, Sight, bGolem, 0.1, &Orders);
		TestTrue(TEXT("Unless it doesn't notice"), !Orders.Goal.IsSet() || Orders.Goal->Y < 20.0);

		FBotSight Stuck = Sight;
		Stuck.DangerId = 0;
		for (const EMonsterState State : { EMonsterState::Pinned, EMonsterState::Held })
		{
			Stuck.Me.State = State;
			FBotMind Under;
			int32 Presses = 0;
			bool bDown = false;
			double Noticed = -1.0;
			for (double Time = 0.0; Time < 2.0; Time += KaijuBot::ThinkStep)
			{
				const bool bNow = KaijuBot::Think(Skill, Under, Stuck, bGolem).Buttons != 0;
				Presses += bNow && !bDown ? 1 : 0;
				Noticed = bNow && Noticed < 0.0 ? Time : Noticed;
				bDown = bNow;
			}
			TestTrue(TEXT("It struggles free, as fast as a person could"), Presses >= 5 && Presses <= 14);
			TestEqual(TEXT("But has to notice first"), Noticed, (double)Skill.Reaction, 0.06);
		}
	}

	// A button that does nothing is left alone for a while.
	FBotMind Mind;
	FBotSight Rubble = Sight;
	Rubble.DangerId = 0;
	Rubble.Me.Health = 0.3;
	Rubble.Rival.At = FVector2D(200.0, 0.0);
	Rubble.Pile = FVector2D(5.0, 0.0);
	int32 Presses = 0;
	bool bDown = false;
	for (double Time = 0.0; Time < 8.0; Time += KaijuBot::ThinkStep)
	{
		const bool bNow = KaijuBot::Think(Skill, Mind, Rubble, true).Holds(EMonsterMove::Signature);
		Presses += bNow && !bDown ? 1 : 0;
		bDown = bNow;
	}
	TestTrue(TEXT("It gives up on a move that doesn't start"), Presses > 0 && Presses <= 4);

	// The same seed thinks the same thoughts.
	FBotMind A(5), B(5);
	Sight.DangerId = 0;
	Sight.Rival.At = FVector2D(40.0, 0.0);
	for (int32 I = 0; I < 200; ++I)
	{
		TestEqual(TEXT("Same seed, same buttons"), KaijuBot::Think(Skill, A, Sight, true).Buttons, KaijuBot::Think(Skill, B, Sight, true).Buttons);
	}
	return true;
}

#endif
