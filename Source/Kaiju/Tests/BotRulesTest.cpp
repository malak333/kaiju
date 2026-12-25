#include "Misc/AutomationTest.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "Bot/BotRules.h"
#include "Match/KaijuMatchData.h"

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

KAIJU_RULES_TEST(FBotLevelsTest, "BotLevels")
bool FBotLevelsTest::RunTest(const FString&)
{
	// Every level plays better than the one below in every way there is, so that one step more is always a step.
	const UKaijuMatchData& Data = *GetDefault<UKaijuMatchData>();
	TestEqual(TEXT("There are ten"), Data.Levels.Num(), 10);
	for (int32 Level = KaijuBot::Easiest; Level < KaijuBot::Hardest; ++Level)
	{
		const FBotSkill& Now = Data.Skill(Level);
		const FBotSkill& Next = Data.Skill(Level + 1);
		const FString Who = FString::Printf(TEXT("Level %d "), Level + 1);
		TestTrue(Who + TEXT("sees sooner"), Next.Reaction < Now.Reaction);
		TestTrue(Who + TEXT("dares more"), Next.Bold > Now.Bold);
		TestTrue(Who + TEXT("rests less"), Next.Rest < Now.Rest);
		TestTrue(Who + TEXT("answers more"), Next.Answers > Now.Answers);
		TestTrue(Who + TEXT("gets out from under more houses"), Next.Dodges > Now.Dodges);
		TestTrue(Who + TEXT("uses the city more"), Next.Cunning > Now.Cunning);
		TestTrue(Who + TEXT("judges better"), Next.Misjudges < Now.Misjudges);
		TestTrue(Who + TEXT("struggles harder"), Next.Mashing > Now.Mashing);
	}
	TestEqual(TEXT("Nobody plays below the first"), Data.Skill(-3).Reaction, Data.Skill(1).Reaction);
	TestEqual(TEXT("Nor above the last"), Data.Skill(99).Reaction, Data.Skill(10).Reaction);
	TestEqual(TEXT("The first has a word"), FString(KaijuBot::LevelWord(1)), FString(TEXT("Gentle")));
	TestEqual(TEXT("So has the last"), FString(KaijuBot::LevelWord(10)), FString(TEXT("Merciless")));
	return true;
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
		// Her middle is far away, but not her nose.
		FBotMind Mind;
		FBotSight Long = Sight;
		Long.MyReach = { 32.0, 34.0, 80.0, 0.9, 32.0, 0.5 };
		Long.RivalReach.Radius = 7.0;
		Long.RivalReach.Front = 27.0;
		Long.RivalReach.Back = 12.0;
		Long.Rival.At = FVector2D(58.0, 0.0);
		Long.Rival.Yaw = 180.0;
		TestEqual(TEXT("From him to her nose"), KaijuBot::GapTo(Long.RivalReach, Long.Rival.At, 180.0, FVector2D::ZeroVector), 24.0, 0.01);
		TestTrue(TEXT("So she is in reach when she faces him"), Pressed(Watch(Mind, Skill, Long, true, 6.0), EMonsterMove::Light));
		Long.Rival.Yaw = 90.0;
		FBotMind Aside;
		TestFalse(TEXT("And out of it when she stands across"), Pressed(Watch(Aside, Skill, Long, true, 6.0), EMonsterMove::Light));
	}
	{
		// She comes at him faster than he could swing.
		FBotMind Mind;
		FBotSight Ram = Sight;
		Ram.Rival.At = FVector2D(60.0, 0.0);
		Ram.Rival.Velocity = FVector2D(-60.0, 0.0);
		Ram.Rival.Yaw = 180.0;
		FBotOrders Orders;
		TestTrue(TEXT("He braces for a ram"), Pressed(Watch(Mind, Skill, Ram, true, 0.1, &Orders), EMonsterMove::Guard));
		TestTrue(TEXT("Turned to it, or it would get him from the side"), Orders.Goal.IsSet() && Orders.Goal->X > 50.0);
		Ram.Me.Yaw = 180.0;
		FBotMind Turned;
		TestFalse(TEXT("But not with his back to it"), Pressed(Watch(Turned, Skill, Ram, true, 0.1), EMonsterMove::Guard));
	}
	{
		// Before a leap she crouches.
		FBotMind Mind;
		FBotSight Leap = Sight;
		Leap.Rival.At = FVector2D(120.0, 0.0);
		Leap.Rival.Velocity = FVector2D(-14.0, 0.0);
		Leap.Rival.State = EMonsterState::Attacking;
		Leap.Rival.bBusy = Leap.Rival.bHeavy = true;
		Leap.Rival.Doing = EMoveKind::Pounce;
		Leap.Rival.ToBlow = 0.1;
		Leap.Rival.Yaw = 180.0;
		TestFalse(TEXT("He doesn't brace too early for a long leap"), Pressed(Watch(Mind, Skill, Leap, true, 0.2), EMonsterMove::Guard));
		Leap.Rival.At.X = 80.0;
		TestTrue(TEXT("He braces before she is on her way"), Pressed(Watch(Mind, Skill, Leap, true, 0.05), EMonsterMove::Guard));
		Leap.Rival.ToBlow = -0.2;
		Leap.Rival.Velocity.X = -70.0;
		FBotOrders Orders;
		Watch(Mind, Skill, Leap, true, 0.7, &Orders);
		TestTrue(TEXT("And stays braced until she is there"), Pressed(Orders.Buttons, EMonsterMove::Guard));
		Leap.Rival.ToBlow = 0.1;
		Leap.Rival.Yaw = 90.0;
		Leap.Rival.Velocity = FVector2D(0.0, 14.0);
		FBotMind Past;
		TestFalse(TEXT("But not for a leap at something else"), Pressed(Watch(Past, Skill, Leap, true, 0.2), EMonsterMove::Guard));
	}
	{
		// She bites him, and nothing else.
		FBotMind Mind;
		FBotSight Bites = Sight;
		Bites.Rival.State = EMonsterState::Attacking;
		Bites.Rival.bBusy = true;
		const uint8 Buttons = Watch(Mind, Skill, Bites, true, 5.0);
		TestTrue(TEXT("He strikes back"), Pressed(Buttons, EMonsterMove::Light));
		TestFalse(TEXT("But doesn't reach for someone who bites"), Pressed(Buttons, EMonsterMove::Grab));
	}
	for (const double OpenFor : { 0.7, 1.5 })
	{
		// She ran into it, and reels.
		FBotMind Mind;
		Mind.Plan = EBotPlan::Guard;
		FBotSight Open = Sight;
		Open.MyReach = { 32.0, 34.0, 80.0, 0.9, 32.0, 0.5 };
		Open.Rival.State = EMonsterState::Staggered;
		Open.Rival.OpenFor = OpenFor;
		const uint8 Buttons = Watch(Mind, Skill, Open, true, 0.2);
		TestTrue(TEXT("He hits or grabs her while she is open"), Pressed(Buttons, EMonsterMove::Light) || Pressed(Buttons, EMonsterMove::Heavy) || Pressed(Buttons, EMonsterMove::Grab));
		TestTrue(TEXT("With nothing that comes too late"), OpenFor > Open.MyReach.HeavyWindUp || !Pressed(Buttons, EMonsterMove::Heavy));
	}
	{
		// She has just rammed him from close up, and is still there.
		FBotMind Mind;
		FBotSight Rammed = Sight;
		Watch(Mind, Skill, Rammed, true, 0.1);
		Rammed.Me.Health = 0.98;
		Rammed.Me.State = EMonsterState::Shoved;
		Watch(Mind, Skill, Rammed, true, 0.3);
		Rammed.Me.State = EMonsterState::Free;
		TestTrue(TEXT("He expects more of it"), Pressed(Watch(Mind, Skill, Rammed, true, 0.05), EMonsterMove::Guard));
		Watch(Mind, Skill, Rammed, true, 0.7);
		TestTrue(TEXT("For a while"), Mind.Plan == EBotPlan::Guard);
		Watch(Mind, Skill, Rammed, true, 0.5);
		TestTrue(TEXT("But not for ever"), Mind.Plan != EBotPlan::Guard);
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
	Sight.MyReach = { 38.0, 37.0, 40.0, 0.4, 38.0, 0.3, 88.0 };
	Sight.MyReach.Radius = 12.0;
	Sight.MyReach.Hop = 18.0;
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
		// Right in front of his fists, and one of them lands.
		FBotMind Mind;
		Mind.Plan = EBotPlan::Bite;
		FBotSight Stung = Sight;
		Stung.Me.Velocity = FVector2D::ZeroVector;
		Stung.Rival.At = FVector2D(35.0, 0.0);
		Watch(Mind, Skill, Stung, false, 0.15);
		TestTrue(TEXT("She bites for as long as it doesn't hurt"), Mind.Plan == EBotPlan::Bite);
		Stung.Me.Health = 0.98;
		Stung.Me.State = EMonsterState::Flinching;
		TestEqual(TEXT("Then she stops"), (int32)Watch(Mind, Skill, Stung, false, Skill.Reaction - 0.05), 0);
		Stung.Me.State = EMonsterState::Free;
		FBotOrders Orders;
		TestEqual(TEXT("And hops"), (int32)Watch(Mind, Skill, Stung, false, 0.2, &Orders), 1 << (int32)EMonsterMove::Guard);
		TestTrue(TEXT("Away from him"), Orders.Goal.IsSet() && Orders.Goal->X < -30.0);
		Stung.Me.Health = 0.96;
		Stung.Me.State = EMonsterState::Shoved;
		Watch(Mind, Skill, Stung, false, 0.7);
		TestEqual(TEXT("Knocked back, she presses early, so that it begins when she is on her feet"), (int32)Watch(Mind, Skill, Stung, false, 0.25), 1 << (int32)EMonsterMove::Guard);
		Stung.Me.State = EMonsterState::Free;
		Stung.Cooldowns[(int32)EMonsterMove::Guard] = 0.5;
		Watch(Mind, Skill, Stung, false, 0.15);
		TestEqual(TEXT("There is no second hop so soon, and she runs"), (int32)Watch(Mind, Skill, Stung, false, 0.5), 0);
		TestTrue(TEXT("Until his fists don't reach her any more"), Mind.Plan == EBotPlan::Evade);
		Stung.Rival.At = FVector2D(90.0, 0.0);
		Watch(Mind, Skill, Stung, false, 0.3);
		TestTrue(TEXT("And then she comes back"), Mind.Plan == EBotPlan::RunUp || Mind.Plan == EBotPlan::Charge);
	}
	{
		// Nose to nose with him, a hop back still leaves her nose in reach.
		FBotMind Mind;
		Mind.Plan = EBotPlan::Bite;
		FBotSight Close = Sight;
		Close.Me.Velocity = FVector2D::ZeroVector;
		Close.MyReach.Radius = 7.0;
		Close.MyReach.Front = 27.0;
		Close.Rival.At = FVector2D(45.0, 0.0);
		Watch(Mind, Skill, Close, false, 0.1);
		Close.Me.Health = 0.98;
		TestFalse(TEXT("She doesn't hop at once, and into the second fist"), Pressed(Watch(Mind, Skill, Close, false, 0.55), EMonsterMove::Guard));
		TestTrue(TEXT("But when it comes"), Pressed(Watch(Mind, Skill, Close, false, 0.2), EMonsterMove::Guard));
	}
	for (const bool bCorner : { false, true })
	{
		// He has her with her back to a wall, or in a corner.
		FBotMind Mind;
		Mind.Plan = EBotPlan::Bite;
		FBotSight Wall = Sight;
		Wall.Me.Velocity = FVector2D::ZeroVector;
		Wall.Rival.At = FVector2D(35.0, 0.0);
		for (int32 I = 0; I < BotWays; ++I)
		{
			const FVector2D One = FVector2D(1.0, 0.0).GetRotated(I * 360.0 / BotWays);
			Wall.Walls[I] = One.X < -0.1 || (bCorner && One.Y < -0.1) ? 0.9 : 0.0;
		}
		Watch(Mind, Skill, Wall, false, 0.1);
		Wall.Me.Health = 0.98;
		FBotOrders Orders;
		Watch(Mind, Skill, Wall, false, 0.1, &Orders);
		TestTrue(TEXT("She gets away along the wall, not into it"), Orders.Goal.IsSet() && Orders.Goal->X > -10.0 && Orders.Goal->X < 40.0 && (bCorner ? Orders.Goal->Y : FMath::Abs(Orders.Goal->Y)) > 50.0);
	}
	for (const double Side : { 1.0, -1.0 })
	{
		// His fist comes, she is a little to one side of it, and her eyes are quick enough.
		FBotMind Mind;
		Mind.Plan = EBotPlan::Bite;
		FBotSight Jab = Sight;
		Jab.Me.Velocity = FVector2D::ZeroVector;
		Jab.Rival.At = FVector2D(35.0, -5.0 * Side);
		Jab.Rival.Yaw = 180.0;
		Jab.Rival.State = EMonsterState::Attacking;
		Jab.Rival.bBusy = true;
		Jab.Rival.ToBlow = 0.15;
		FBotOrders Orders;
		const uint8 Buttons = Watch(Mind, Skill, Jab, false, 0.05, &Orders);
		TestTrue(TEXT("She slips past it, round to his back"), Pressed(Buttons, EMonsterMove::Guard) && Orders.Goal.IsSet() && Orders.Goal->Y * Side > 30.0);
		TestTrue(TEXT("And goes on biting"), Mind.Plan == EBotPlan::Bite);

		FBotMind Late;
		Late.Plan = EBotPlan::Bite;
		Jab.Rival.ToBlow = 0.03;
		TestFalse(TEXT("Seen too late, it is no use"), Pressed(Watch(Late, Skill, Jab, false, 0.05), EMonsterMove::Guard));
	}
	for (const double Side : { 1.0, -1.0 })
	{
		// He curls up 90 m away, and she runs at him.
		FBotMind Mind;
		Mind.Plan = EBotPlan::Charge;
		FBotSight Boulder = Sight;
		Boulder.RivalReach.Roll = 24.0;
		Boulder.Rival.At = FVector2D(90.0, -4.0 * Side);
		Boulder.Rival.Yaw = 180.0;
		Boulder.Rival.State = EMonsterState::Attacking;
		Boulder.Rival.bBusy = Boulder.Rival.bHeavy = true;
		Boulder.Rival.Doing = EMoveKind::Roll;
		Boulder.Rival.ToBlow = 0.4;
		FBotOrders Orders;
		TestEqual(TEXT("She doesn't hop before it rolls"), (int32)Watch(Mind, Skill, Boulder, false, 0.3, &Orders), 0);
		TestTrue(TEXT("But gets out of its line, the short way"), Orders.Goal.IsSet() && Orders.Goal->Y * Side > 50.0);
		Boulder.Rival.ToBlow = -0.5;
		Boulder.Rival.Velocity = FVector2D(-40.0, 0.0);
		Boulder.Rival.At.X = 60.0;
		TestEqual(TEXT("Nor while it is still on its way"), (int32)Watch(Mind, Skill, Boulder, false, 0.2), 0);
		Boulder.Rival.At.X = 44.0;
		TestEqual(TEXT("She hops through it when it is there"), (int32)Watch(Mind, Skill, Boulder, false, 0.05), 1 << (int32)EMonsterMove::Guard);
		Boulder.Rival.bSpent = true;
		Boulder.Rival.Velocity = FVector2D(-12.0, 0.0);
		FBotMind Fresh;
		Fresh.Plan = EBotPlan::Charge;
		Watch(Fresh, Skill, Boulder, false, 0.2, &Orders);
		TestTrue(TEXT("While he uncurls she has nothing to fear from him"), Orders.Goal.IsSet() && FMath::Abs(Orders.Goal->Y) < 20.0);
		Boulder.Rival.bSpent = false;
		Boulder.Rival.At.X = -30.0;
		Watch(Mind, Skill, Boulder, false, 0.3, &Orders);
		TestTrue(TEXT("Once it is past she goes on with what she was at"), Mind.Plan == EBotPlan::Charge || Mind.Plan == EBotPlan::RunUp);
	}
	for (const bool bTwice : { true, false })
	{
		// Hurt once, or twice one after the other, and then she is in front of him again.
		FBotMind Mind;
		FBotSight Again = Sight;
		Again.Me.Velocity = FVector2D::ZeroVector;
		Again.Rival.At = FVector2D(90.0, 0.0);
		Again.Me.Health = 0.98;
		Watch(Mind, Skill, Again, false, 1.0);
		Again.Me.Health = bTwice ? 0.96 : 0.98;
		Watch(Mind, Skill, Again, false, 3.0);
		Mind.Plan = EBotPlan::Charge;
		Mind.PlanFor = 1.0;
		Again.Rival.At = FVector2D(35.0, 0.0);
		Watch(Mind, Skill, Again, false, 0.05);
		TestEqual(TEXT("After two in a row she doesn't stay to bite"), Mind.Plan == EBotPlan::Bite, !bTwice);
	}
	for (const bool bHeavy : { true, false })
	{
		// She is looking for a run-up when his blow has just gone past.
		FBotMind Mind;
		Mind.Plan = EBotPlan::RunUp;
		FBotSight Missed = Sight;
		Missed.Me.Velocity = FVector2D(-20.0, 0.0);
		Missed.Rival.At = FVector2D(55.0, 0.0);
		Missed.Rival.State = EMonsterState::Attacking;
		Missed.Rival.bBusy = true;
		Missed.Rival.bHeavy = bHeavy;
		Missed.RunUp = FVector2D(-90.0, 0.0);
		Watch(Mind, Skill, Missed, false, 0.05);
		TestEqual(TEXT("Only the big one is worth turning round for"), Mind.Plan == EBotPlan::Charge, bHeavy);
	}
	{
		// She goes for his shoulder.
		FBotMind Mind;
		Mind.Plan = EBotPlan::Bite;
		Mind.Bites = 10;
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

		// Whoever beats the other one down gets a full ultimate for it, and should still have it when the fight goes on.
		FBotSight Beaten = Sight;
		Beaten.DangerId = 0;
		Beaten.Me.Ultimate = 1.0;
		Beaten.Rival.At = FVector2D(40.0, 0.0);
		Beaten.Rival.Health = 0.0;
		for (const EMonsterState State : { EMonsterState::Launched, EMonsterState::Fallen })
		{
			Beaten.Rival.State = State;
			FBotMind Above;
			TestEqual(TEXT("Nobody beaten is worth a move, not even while the last blow still carries it away"), (int32)Watch(Above, Skill, Beaten, bGolem, 3.0), 0);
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
