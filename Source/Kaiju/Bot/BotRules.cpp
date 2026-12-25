#include "Bot/BotRules.h"

namespace
{
	/** Seconds a finger stays on a button, and at least between two presses */
	constexpr double TapTime = 0.1;
	constexpr double TapGap = 0.1;
	/** A press that hasn't done anything after this long did nothing, and is not tried again for a while. */
	constexpr double AnswerTime = 0.4;
	constexpr double GiveUpTime = 12.0;
	/** Seconds before a blow lands at which a hop takes her out of it */
	constexpr double HopBefore = 0.45;
	/** Seconds it takes her to be gone after the button went down, and the whole hop */
	constexpr double SeenInTime = 0.1;
	constexpr double HopTakes = 0.45;
	/** So long before a boulder reaches her she hops through it. */
	constexpr double HopThrough = 0.25;
	/** m/s a boulder has at least as soon as it rolls */
	constexpr double SlowBoulder = 16.0;
	/** Pressed so many seconds too early, a button still counts. */
	constexpr double TooEarly = 0.2;
	/** Nose to nose one hop back is not enough. So long after it hurt she hops through the next fist instead. */
	constexpr double HopAfter = 0.6;
	/** Two blows within so many seconds are one after the other. That makes her wary, and the better she is, the longer she remembers it. */
	constexpr double InARow = 2.0;
	constexpr double WaryFor = 27.0;
	/** Seconds before someone who runs at it can hit that it answers: time for him to plant his feet, and for her to be gone */
	constexpr double AnswerBefore = 0.5;
	/** Metres from which her leap arrives before he has to let go of the ground again */
	constexpr double LeapNear = 90.0;
	/** Seconds until it judges a distance anew */
	constexpr double JudgeTime = 0.8;
	/** m/s of the rival at which it is twice as easy to misjudge */
	constexpr double Dazzling = 25.0;

	/** One thought, with short names for everything it looks at. */
	struct FThought
	{
		const FBotSkill& Skill;
		FBotMind& Mind;
		const FBotSight& See;
		const bool bGolem;
		FBotOrders Orders;

		const FVector2D To = See.Rival.At - See.Me.At;
		const double Distance = To.Size();
		/** To the rival's nearest side, and from the rival to its own */
		const double Gap = KaijuBot::GapTo(See.RivalReach, See.Rival.At, See.Rival.Yaw, See.Me.At);
		const double RivalGap = KaijuBot::GapTo(See.MyReach, See.Me.At, See.Me.Yaw, See.Rival.At);
		const FVector2D Way = To.GetSafeNormal();
		const double Off = Turn(To, See.Me.Yaw);
		/** m/s at which the rival comes nearer */
		const double Closing = -(See.Rival.Velocity | Way);

		static double Turn(const FVector2D& Towards, double Yaw)
		{
			return FMath::Abs(FMath::FindDeltaAngleDegrees(Yaw, FMath::RadiansToDegrees(FMath::Atan2(Towards.Y, Towards.X))));
		}

		bool Chance(double Share) { return Mind.Random.FRand() < Share; }

		void Go(EBotPlan Plan)
		{
			Mind.Plan = Plan;
			Mind.PlanFor = 0.0;
			Mind.Bites = 0;
		}

		void MoveTo(const FVector2D& Goal, bool bSprint, bool bStraight = false)
		{
			Orders.Goal = Goal;
			Orders.bSprint = bSprint;
			Orders.bStraight = bStraight;
		}

		bool CanPress(EMonsterMove Move) const
		{
			return !Mind.Pressing && Mind.NextPress <= 0.0 && Mind.Useless[(int32)Move] <= 0.0 && See.Cooldowns[(int32)Move] <= TooEarly;
		}

		/** Longer than a tap holds the button: some moves gain by it. */
		bool Tap(EMonsterMove Move, double For = TapTime)
		{
			if (!CanPress(Move))
			{
				return false;
			}
			Mind.Pressing = Move;
			Mind.PressFor = For;
			Mind.NextPress = For + TapGap;
			if (See.Me.State == EMonsterState::Free && Mind.Tried[(int32)Move] <= 0.0)
			{
				Mind.Tried[(int32)Move] = AnswerTime;
			}
			return true;
		}

		/** His blows weigh three of hers, so he takes his time between them on any level, and she doesn't. */
		void RestAWhile() { Mind.Resting = (bGolem ? 1.95 + Skill.Rest * 0.35 : Skill.Rest * 0.5) * Mind.Random.FRandRange(0.5f, 1.5f); }

		/** She lives by not being where the blow lands, so she watches out for it more than he does. */
		double WatchesOut() const { return bGolem ? Skill.Answers : FMath::Pow(Skill.Answers, 0.35f); }

		/** His feet planted, turned to whatever comes, and for Longer if he can't see it yet */
		bool Plant(double Longer = 0.0)
		{
			if (Mind.Useless[(int32)EMonsterMove::Guard] > 0.0 || Off > 60.0)
			{
				return false;
			}
			Mind.Tried[(int32)EMonsterMove::Guard] = AnswerTime;
			Go(EBotPlan::Guard);
			Mind.PlanFor = -Longer;
			MoveTo(See.Rival.At, false, true);
			Orders.Hold(EMonsterMove::Guard);
			return true;
		}

		/** Out of here, for as long as his fists still reach her */
		void GetAway()
		{
			RestAWhile();
			Go(EBotPlan::Evade);
			Mind.bHadEnough = true;
		}

		/** She is close enough for his fists, or will be when he has taken a step or she has turned her tail to him. */
		bool InReach() const { return FMath::Min(RivalGap, Distance - See.MyReach.Back - See.MyReach.Radius) < See.RivalReach.Light + 5.0 && !See.Rival.IsDown(); }

		/** The way nearest to the one she wants that doesn't end at a wall: along it, or past him if she is in a corner. */
		FVector2D Open(const FVector2D& Wish) const;

		/** That many, and she is gone again */
		int32 MostBites() const { return 1 + FMath::RoundToInt32(Skill.Bold * 3.0); }

		/** She is on her feet, or only busy with a bite: a hop starts at once. */
		bool CanHop() const { return !bGolem && (See.Me.State == EMonsterState::Free || (See.Me.State == EMonsterState::Attacking && !See.Me.bHeavy)); }

		void Remember();
		bool Helpless();
		bool DodgeFall();
		/** Each of these is true if it decides what happens now: feet planted until the blow is over, out of the boulder's way, away from him, past his fist */
		bool KeepGuard();
		bool DodgeBoulder();
		bool KeepAway();
		bool SlipPast();
		bool Answer();
		void Golem();
		void Fenrir();
		/** Off a wall she turns at once, and keeps her gears. */
		void KickOffWall(const FVector2D& Goal);
	};
}

FVector2D FThought::Open(const FVector2D& Wish) const
{
	constexpr double Step = 360.0 / BotWays;
	const double Wished = FMath::RadiansToDegrees(FMath::Atan2(Wish.Y, Wish.X));
	if (See.Walls[(FMath::RoundToInt32(Wished / Step) + BotWays) % BotWays] < 0.4)
	{
		return Wish;
	}
	FVector2D Best = Wish;
	double BestValue = -1e9;
	for (int32 I = 0; I < BotWays; ++I)
	{
		const FVector2D One = FVector2D(1.0, 0.0).GetRotated(I * Step);
		// Of two ways that are as good she keeps to the one she is already on.
		const double Value = (One | Wish) - See.Walls[I] * 2.0 + (One | See.Me.Velocity.GetSafeNormal()) * 0.2;
		if (Value > BestValue)
		{
			BestValue = Value;
			Best = One;
		}
	}
	return Best;
}

void FThought::Remember()
{
	constexpr double Dt = KaijuBot::ThinkStep;
	Mind.PlanFor += Dt;
	Mind.Resting = FMath::Max(0.0, Mind.Resting - Dt);
	Mind.NextPress = FMath::Max(0.0, Mind.NextPress - Dt);
	Mind.NextChance = FMath::Max(0.0, Mind.NextChance - Dt);
	Mind.CaughtFor = See.Me.State == EMonsterState::Pinned || See.Me.State == EMonsterState::Held ? Mind.CaughtFor + Dt : 0.0;
	Mind.HurtAgo += Dt;
	Mind.Wary = FMath::Max(0.0, Mind.Wary - Dt);
	Mind.JabSeen = FMath::Max(0.0, Mind.JabSeen - Dt);
	Mind.SlipsFor = FMath::Max(0.0, Mind.SlipsFor - Dt);
	// A scratch doesn't bother him.
	if (Mind.HealthThen - See.Me.Health > (bGolem ? 0.01 : 0.0))
	{
		if (Chance(WatchesOut()))
		{
			Mind.bHadEnough = true;
			Mind.Wary = Mind.HurtAgo < InARow ? WaryFor * Skill.Answers : Mind.Wary;
		}
		Mind.HurtAgo = 0.0;
	}
	Mind.HealthThen = See.Me.Health;
	if ((Mind.WrongFor -= Dt) <= 0.0)
	{
		Mind.WrongFor = JudgeTime;
		Mind.Wrong = Mind.Random.FRandRange(-1.f, 1.f);
	}
	if (Mind.Pressing && (Mind.PressFor -= Dt) <= 0.0)
	{
		Mind.Pressing.Reset();
	}
	for (int32 I = 0; I < MonsterMoves; ++I)
	{
		Mind.Useless[I] = FMath::Max(0.0, Mind.Useless[I] - Dt);
		if (See.Me.State != EMonsterState::Free)
		{
			Mind.Tried[I] = 0.0;
		}
		else if (Mind.Tried[I] > 0.0 && (Mind.Tried[I] -= Dt) <= 0.0)
		{
			Mind.Useless[I] = GiveUpTime;
		}
	}
}

bool FThought::Helpless()
{
	if (!See.Me.IsDown() && See.Me.State != EMonsterState::Staggered)
	{
		return false;
	}
	Mind.bBlowSeen = false;
	if (Mind.CaughtFor > Skill.Reaction && Mind.NextPress <= 0.0)
	{
		Tap(EMonsterMove::Light);
		Mind.NextPress = 1.0 / FMath::Max(1.f, Skill.Mashing);
	}
	if (Mind.Plan != EBotPlan::Approach)
	{
		Go(EBotPlan::Approach);
	}
	return true;
}

bool FThought::DodgeFall()
{
	if (!See.DangerId)
	{
		return false;
	}
	if (Mind.KnownDanger != See.DangerId)
	{
		Mind.KnownDanger = See.DangerId;
		Mind.bDodgesIt = Chance(Skill.Dodges);
	}
	if (!Mind.bDodgesIt)
	{
		return false;
	}
	MoveTo(See.Me.At + See.WayOut * 40.0, true, true);
	return true;
}

bool FThought::KeepGuard()
{
	if (Mind.Plan != EBotPlan::Guard)
	{
		return false;
	}
	// Turned towards the blow, until it is over. Whoever ran into it is open now.
	MoveTo(See.Rival.At, false, true);
	const bool bStillComing = See.Rival.ToBlow >= 0.0 || See.Rival.Does(EMoveKind::Pounce) || (Closing > 20.0 && Gap < 50.0);
	if (See.Rival.IsOpen() || Mind.PlanFor > 1.3 || (Mind.PlanFor > 0.4 && !bStillComing))
	{
		Go(EBotPlan::Approach);
		Mind.Resting = 0.0;
		return false;
	}
	Orders.Hold(EMonsterMove::Guard);
	return true;
}

bool FThought::DodgeBoulder()
{
	// While he uncurls he hits nobody any more, and that is her chance.
	if (!See.Rival.Does(EMoveKind::Roll) || See.Rival.bSpent || Turn(-To, See.Rival.Yaw) > 75.0 || Distance > 130.0)
	{
		Mind.bBoulderSeen = false;
		return false;
	}
	if (!Mind.bBoulderSeen)
	{
		Mind.bBoulderSeen = true;
		Mind.bDodgesBoulder = Chance(WatchesOut());
	}
	if (!Mind.bDodgesBoulder)
	{
		return false;
	}
	// Out of its line from the moment he curls up, on the side she is already on. It turns with her, so in the end she has to hop through it.
	const FVector2D Line = FVector2D(1.0, 0.0).GetRotated(See.Rival.Yaw);
	Mind.EvadeTo = See.Me.At + Open(Line.GetRotated((Line ^ -To) >= 0.0 ? 90.0 : -90.0)) * 60.0;
	MoveTo(Mind.EvadeTo, true, true);
	const double Arrives = FMath::Max(0.0, See.Rival.ToBlow) + FMath::Max(0.0, RivalGap - See.RivalReach.Roll) / FMath::Max(SlowBoulder, Closing);
	if (Arrives < HopThrough)
	{
		Tap(EMonsterMove::Guard);
	}
	return true;
}

bool FThought::KeepAway()
{
	// Knocked about she can't hop, but what she presses now begins the moment she can.
	const bool bReels = See.Me.State == EMonsterState::Flinching || See.Me.State == EMonsterState::Shoved;
	if (Mind.bHadEnough && (CanHop() || bReels) && Mind.Plan != EBotPlan::Evade)
	{
		// In front of somebody who only ever swings his fists it hurts, and staying won't make it better. The next bite has to wait.
		Mind.bHadEnough = false;
		if (InReach())
		{
			Mind.Pressing.Reset();
			GetAway();
		}
	}
	if (Mind.Plan != EBotPlan::Evade)
	{
		return false;
	}
	const bool bFlees = Mind.bHadEnough && InReach();
	if (Mind.PlanFor > (bFlees ? 3.0 : 0.7))
	{
		Mind.bHadEnough = false;
		Go(EBotPlan::RunUp);
		return false;
	}
	if (bFlees)
	{
		Mind.EvadeTo = See.Me.At + Open(-Way) * 80.0;
	}
	MoveTo(Mind.EvadeTo, true, true);
	const bool bHeavyComes = See.Rival.bHeavy && !See.Rival.Does(EMoveKind::Roll) && See.Rival.ToBlow >= 0.0 && See.Rival.ToBlow < HopBefore;
	const bool bOutOfIt = RivalGap + See.MyReach.Hop > See.RivalReach.Light + 3.0;
	if (bHeavyComes || (bFlees && (CanHop() || bReels) && Mind.HurtAgo > (bOutOfIt ? Skill.Reaction : HopAfter)))
	{
		Tap(EMonsterMove::Guard);
	}
	return true;
}

bool FThought::SlipPast()
{
	if (Mind.SlipsFor <= 0.0)
	{
		// His fist is only seen coming by quick eyes, and each one is worth one look.
		const bool bJab = See.Rival.State == EMonsterState::Attacking && !See.Rival.bHeavy && See.Rival.ToBlow > SeenInTime && InReach() && Turn(-To, See.Rival.Yaw) < 60.0;
		if (!bJab || !CanHop() || Mind.JabSeen > 0.0)
		{
			return false;
		}
		Mind.JabSeen = See.Rival.ToBlow;
		if (!Chance(WatchesOut()))
		{
			return false;
		}
		Mind.Pressing.Reset();
		Mind.NextPress = 0.0;
		if (!Tap(EMonsterMove::Guard))
		{
			return false;
		}
		// Round him on the side she is already on, so it brings her nearer to his back, and she can stay with him.
		const double Side = FMath::FindDeltaAngleDegrees(See.Rival.Yaw + 180.0, FMath::RadiansToDegrees(FMath::Atan2(To.Y, To.X)));
		Mind.EvadeTo = See.Me.At + Open(Way.GetRotated(Side >= 0.0 ? -90.0 : 90.0)) * 60.0;
		Mind.SlipsFor = HopTakes;
	}
	MoveTo(Mind.EvadeTo, true, true);
	return true;
}

bool FThought::Answer()
{
	if (KeepGuard() || (!bGolem && (DodgeBoulder() || KeepAway() || SlipPast())))
	{
		return true;
	}
	const bool bAtMe = Turn(-To, See.Rival.Yaw) < See.RivalReach.HeavyArc + 15.0;
	const bool bSwing = See.Rival.bHeavy && !See.Rival.Does(EMoveKind::Roll) && See.Rival.ToBlow > 0.0 && bAtMe && RivalGap < See.RivalReach.Heavy + FMath::Max(0.0, Closing) * See.Rival.ToBlow;
	// Her ram and her leap hit from far ahead of her, but before a leap she crouches.
	const bool bRam = bGolem && Closing > 28.0 && RivalGap - See.RivalReach.Heavy < Closing * AnswerBefore && See.Rival.State != EMonsterState::Launched;
	const bool bLeap = See.Rival.Does(EMoveKind::Pounce) && RivalGap > See.RivalReach.Heavy && RivalGap < LeapNear && Turn(-To, See.Rival.Yaw) < 30.0;
	if (!bSwing && !bRam && !bLeap)
	{
		Mind.bBlowSeen = false;
		return false;
	}
	if (Mind.bBlowSeen)
	{
		return false;
	}
	// Out of a bite she can still hop.
	if (See.Me.State != EMonsterState::Free && !CanHop())
	{
		return false;
	}
	Mind.bBlowSeen = true;
	if (!Chance(WatchesOut()))
	{
		return false;
	}
	if (bGolem)
	{
		return Plant();
	}
	// His fist sweeps half the street, so there is no way past it, only back.
	Mind.EvadeTo = See.Me.At + Open(-Way.GetRotated(Mind.Wrong * 25.0)) * 70.0;
	// The hop only helps if it is the blow it hops away from, so it waits for the last moment.
	Go(EBotPlan::Evade);
	MoveTo(Mind.EvadeTo, true, true);
	if (See.Rival.ToBlow < HopBefore)
	{
		Tap(EMonsterMove::Guard);
	}
	return true;
}

void FThought::Golem()
{
	const bool bHurt = See.Me.Health < 0.5;
	const bool bOut = See.Rival.IsOut();

	if (Mind.bHadEnough && See.Me.State == EMonsterState::Free)
	{
		// Whoever has just rammed him and is still there does it again, and too fast for him to see it coming.
		Mind.bHadEnough = false;
		if (!bOut && RivalGap < See.RivalReach.Heavy && Plant(0.6))
		{
			return;
		}
	}

	if (See.Me.Ultimate >= 1.0 && !bOut && Mind.NextChance <= 0.0 && (Distance < 48.0 || (See.DamagedNear > 0 && Distance < 110.0)))
	{
		if (Tap(EMonsterMove::Ultimate))
		{
			// If she knocks it out of his hands, the next one has to wait for a better moment.
			Mind.NextChance = Mind.Random.FRandRange(2.f, 4.f);
			return;
		}
	}

	// With her in his hands he turns towards the nearest wall.
	Mind.ThrowFor = See.Me.State == EMonsterState::Free && Mind.Tried[(int32)EMonsterMove::Grab] <= 0.0 ? 0.0 : FMath::Max(0.0, Mind.ThrowFor - KaijuBot::ThinkStep);
	if (Mind.ThrowFor > 0.0 && See.Wall)
	{
		MoveTo(*See.Wall, false, true);
		return;
	}

	switch (Mind.Plan)
	{
	case EBotPlan::Rebuild:
		if (!See.Pile || !bHurt || Mind.PlanFor > 12.0 || (Distance < 45.0 && Closing > 5.0 && !See.Rival.IsDown()))
		{
			Go(EBotPlan::Approach);
			break;
		}
		if (FVector2D::Distance(*See.Pile, See.Me.At) > 26.0)
		{
			MoveTo(*See.Pile, true);
		}
		else
		{
			Tap(EMonsterMove::Signature);
			if (Mind.Useless[(int32)EMonsterMove::Signature] > 0.0)
			{
				Go(EBotPlan::Approach);
			}
		}
		return;

	case EBotPlan::Roll:
		// Rolls for as long as the button is down: up to her, and a little past.
		if (Mind.PlanFor > 0.3 && !See.Me.Does(EMoveKind::Roll))
		{
			Go(EBotPlan::Approach);
			RestAWhile();
			break;
		}
		MoveTo(See.Rival.At + See.Rival.Velocity * FMath::Min(1.5, Distance / 38.0), true, true);
		if (Mind.PlanFor < 5.0 && (Mind.PlanFor < 1.2 || (Off < 60.0 && See.Rival.State != EMonsterState::Launched)))
		{
			Orders.Hold(EMonsterMove::Travel);
		}
		return;

	case EBotPlan::Hammer:
		if (!See.Hammer || Mind.PlanFor > 3.0)
		{
			Go(EBotPlan::Approach);
			break;
		}
		MoveTo(*See.Hammer, false, true);
		if (FThought::Turn(*See.Hammer - See.Me.At, See.Me.Yaw) < 25.0 && Tap(EMonsterMove::Heavy))
		{
			Go(EBotPlan::Approach);
			RestAWhile();
		}
		return;

	default:
		break;
	}

	// Every now and then he looks round for something better than walking at her.
	if (Mind.NextChance <= 0.0 && See.Me.State == EMonsterState::Free)
	{
		Mind.NextChance = Mind.Random.FRandRange(1.2f, 2.4f);
		const bool bSafe = Distance > 65.0 || See.Rival.IsDown();
		if (bHurt && bSafe && See.Pile && Mind.Useless[(int32)EMonsterMove::Signature] <= 0.0 && Chance(Skill.Cunning))
		{
			Go(EBotPlan::Rebuild);
			return;
		}
		if (See.Hammer && !bOut && Chance(Skill.Cunning))
		{
			Go(EBotPlan::Hammer);
			return;
		}
		if (Distance > 50.0 && Distance < 130.0 && See.bClear && !bOut && Off < 25.0 && Mind.Useless[(int32)EMonsterMove::Travel] <= 0.0 && Chance(Skill.Bold * 0.2))
		{
			Go(EBotPlan::Roll);
			Orders.Hold(EMonsterMove::Travel);
			Mind.Tried[(int32)EMonsterMove::Travel] = AnswerTime;
			return;
		}
	}

	if (bOut)
	{
		// Room for her to get up in. It is the storm's turn to talk.
		if (Distance < 55.0)
		{
			MoveTo(See.Me.At - Way * 40.0, false);
		}
		return;
	}

	const double Misjudged = Mind.Wrong * Skill.Misjudges * (1.0 + See.Rival.Velocity.Size() / Dazzling);
	// Out of a brace he can strike at once.
	if (Mind.Resting <= 0.0 && (See.Me.State == EMonsterState::Free || See.Me.Does(EMoveKind::Brace)) && See.Rival.State != EMonsterState::Launched)
	{
		const bool bSlow = See.Rival.Velocity.Size() < 12.0;
		// Open is the moment for the biggest blow there is, if she stays open until it lands.
		if (See.Rival.OpenFor > See.MyReach.HeavyWindUp && Gap < See.MyReach.Heavy - 3.0 && Off < See.MyReach.HeavyArc && Chance(Skill.Bold * 0.6) && Tap(EMonsterMove::Heavy))
		{
			RestAWhile();
			return;
		}
		// Any bite shakes his hands off, so they are for someone who can't bite. Now and then he tries his luck.
		const double Grabs = See.Rival.OpenFor > See.MyReach.GrabWindUp || See.Rival.Does(EMoveKind::Unchained) ? 0.4 : bSlow && !See.Rival.bBusy ? 0.02 : 0.0;
		if (Gap < See.MyReach.Grab - 3.0 && Off < 35.0 && Chance(Skill.Bold * Grabs) && Tap(EMonsterMove::Grab))
		{
			Mind.ThrowFor = 2.0;
			RestAWhile();
			return;
		}
		// Mostly she doesn't, and someone who bites him hops away from it too. His fist is quick enough for both.
		if (Gap < See.MyReach.Light - 2.0 && Off < 40.0 && Chance(Skill.Bold * (See.Rival.IsOpen() ? 0.6 : 0.1)) && Tap(EMonsterMove::Light))
		{
			Mind.Bites = 1;
			return;
		}
		if (KaijuBot::WouldLand(See, See.MyReach.Heavy, See.MyReach.HeavyArc - 25.0, See.MyReach.HeavyWindUp, Misjudged) && Chance(Skill.Bold * 0.06) && Tap(EMonsterMove::Heavy))
		{
			RestAWhile();
			return;
		}
	}
	// The second jab, the one that pushes.
	if (Mind.Bites == 1 && See.Me.State == EMonsterState::Attacking)
	{
		Mind.Bites = 0;
		if (Chance(Skill.Bold))
		{
			Tap(EMonsterMove::Light);
		}
		RestAWhile();
	}

	// Close enough to hit is close enough, but he keeps turning towards her.
	const bool bFar = Gap > See.MyReach.Light * 0.6;
	const FVector2D Meet = See.Rival.At + See.Rival.Velocity * FMath::Min(0.8, Distance / 80.0);
	if (bFar || Off > 12.0)
	{
		MoveTo(bFar ? Meet : See.Rival.At, Gap > 35.0 && Mind.Resting <= 0.0, !bFar);
	}
}

void FThought::KickOffWall(const FVector2D& Goal)
{
	if (See.Wall && See.Me.Gear >= 1 && See.Me.State == EMonsterState::Free && Mind.NextChance <= 0.0 && FVector2D::Distance(*See.Wall, See.Me.At) < 20.0
		&& Turn(*See.Wall - See.Me.At, See.Me.Yaw) < 70.0 && Turn(Goal - See.Me.At, See.Me.Yaw) > 65.0)
	{
		Mind.NextChance = 1.0;
		if (Chance(Skill.Cunning))
		{
			Tap(EMonsterMove::Travel);
		}
	}
}

void FThought::Fenrir()
{
	const double Speed = See.Me.Velocity.Size();
	const bool bOut = See.Rival.IsOut();
	// He plants himself for something that isn't a blow, or his biggest one has just missed: the best moment to be a nuisance. After a jab
	// the next one is on its way before she is there.
	const bool bBusy = See.Rival.Does(EMoveKind::Rebuild) || See.Rival.OpenFor > 0.4 || (See.Rival.State == EMonsterState::Attacking && See.Rival.bHeavy && See.Rival.ToBlow < 0.0 && See.Rival.Velocity.Size() < 4.0);
	// Teeth and shoulder both lose against somebody who punches without a pause. Only the leap is worth it, and that needs a run-up.
	const bool bWary = Mind.Wary > 0.0;
	// Running into a Brace is the worst that can happen to her.
	const bool bBraced = See.Rival.Does(EMoveKind::Brace) && Turn(-To, See.Rival.Yaw) < 65.0;

	if (See.Me.Ultimate >= 1.0 && !bOut && !InReach() && Distance < 160.0 && See.Me.State == EMonsterState::Free && Tap(EMonsterMove::Ultimate))
	{
		return;
	}
	if (Mind.Plan == EBotPlan::Approach || Mind.Plan == EBotPlan::Rebuild || Mind.Plan == EBotPlan::Hammer)
	{
		Go(Gap < 35.0 && !bOut && !bWary && Chance(Skill.Bold * 0.7) ? EBotPlan::Bite : EBotPlan::RunUp);
	}

	switch (Mind.Plan)
	{
	case EBotPlan::RunUp:
	{
		const bool bRunning = See.bClear && Off < 30.0 && (bWary ? See.Me.Gear >= 1 && Distance > 75.0 : Distance > 60.0);
		if (!bOut && Mind.Resting <= 0.0 && (bRunning || bBusy || (Mind.PlanFor > 1.0 && !See.RunUp) || Mind.PlanFor > 9.0))
		{
			Go(EBotPlan::Charge);
			break;
		}
		const FVector2D Goal = See.RunUp ? *See.RunUp : See.Me.At + Open(-Way) * 70.0;
		if (FVector2D::Distance(Goal, See.Me.At) < 22.0)
		{
			if (!bOut)
			{
				Go(EBotPlan::Charge);
				break;
			}
			// She waits there, turned to him.
			if (Off > 15.0)
			{
				MoveTo(See.Rival.At, false, true);
			}
			return;
		}
		MoveTo(Goal, true);
		KickOffWall(Goal);
		return;
	}

	case EBotPlan::Charge:
	{
		if (bOut || Mind.PlanFor > 7.0 || (bBraced && Gap < 45.0 && Chance(Skill.Answers * 0.4)))
		{
			Go(EBotPlan::RunUp);
			return;
		}
		// Nose to nose and without a run-up there is no ram, only waiting for his fist.
		if (Mind.PlanFor > 0.3 && Speed < 14.0 && Gap < See.MyReach.Light + 4.0)
		{
			bWary ? GetAway() : Go(EBotPlan::Bite);
			return;
		}
		// Where he will be when she gets there, and a little wrong.
		const double Time = Distance / FMath::Max(Speed, 25.0);
		MoveTo(See.Rival.At + See.Rival.Velocity * FMath::Min(Time, 1.0), true, See.bClear && Distance < 90.0);
		if (See.Me.State == EMonsterState::Free && Off < 22.0 && See.bClear)
		{
			const double Lands = See.MyReach.Pounce + See.MyReach.Light * 0.6;
			if (See.Me.Gear >= 1 && !bBraced && Gap > 40.0 && Gap + See.Rival.Velocity.Size() < Lands && Mind.NextChance <= 0.0)
			{
				Mind.NextChance = 1.2;
				if (Chance(bWary ? 1.0 : Skill.Bold * 0.9) && Tap(EMonsterMove::Signature))
				{
					return;
				}
			}
			const double Misjudged = (0.3 + Mind.Wrong * 0.7) * Skill.Misjudges;
			if (Gap < See.MyReach.Heavy * 0.7 + Speed * See.MyReach.HeavyWindUp + Misjudged)
			{
				if (Speed > 24.0 && Tap(EMonsterMove::Heavy))
				{
					Mind.Resting = 0.0;
				}
				!bWary && Chance(Skill.Bold * 0.7) ? Go(EBotPlan::Bite) : GetAway();
			}
		}
		return;
	}

	case EBotPlan::Bite:
	{
		if (See.Me.Does(EMoveKind::Drag) && See.Me.ToBlow > 0.0)
		{
			// Her jaws close on what is in front of her, so she stays turned to him until they have.
			MoveTo(See.Rival.At, Gap > 25.0, true);
			return;
		}
		if (bOut || Mind.PlanFor > 3.2 || Mind.Bites >= MostBites())
		{
			// Out of his reach first, and only then round for another run. With him in her jaws that is straight on, past where he stood.
			const FVector2D Away = See.Me.Does(EMoveKind::Drag) ? Way : -Way.GetRotated(Mind.Wrong > 0.0 ? 35.0 : -35.0);
			RestAWhile();
			Go(EBotPlan::Evade);
			Mind.EvadeTo = See.Me.At + Open(Away) * 80.0;
			MoveTo(Mind.EvadeTo, true, true);
			if (Gap < 40.0)
			{
				Tap(EMonsterMove::Guard);
			}
			return;
		}
		// Round to his back, where he can't hit.
		const double Back = FMath::DegreesToRadians(See.Rival.Yaw + 180.0);
		const FVector2D Behind = See.Rival.At + FVector2D(FMath::Cos(Back), FMath::Sin(Back)) * (See.RivalReach.Radius + 8.0);
		const bool bInReach = Gap < See.MyReach.Light - 1.0 && !bBraced;
		MoveTo(bInReach ? See.Rival.At : Behind, Gap > 25.0, Distance < 45.0);
		// What she begins with she decides once she is free to do it. A grab that had to wait would only close behind him.
		if (bInReach && Off < 35.0 && Mind.Resting <= 0.0 && !Mind.bHadEnough && (Mind.Bites > 0 || See.Me.State == EMonsterState::Free))
		{
			if (Mind.Bites == 0 && !See.Rival.IsDown() && Chance(Skill.Bold * 0.075) && Tap(EMonsterMove::Grab, 1.4))
			{
				Mind.Bites = MostBites();
			}
			else if (Chance(Skill.Bold * 0.5) && Tap(EMonsterMove::Light))
			{
				++Mind.Bites;
			}
		}
		return;
	}

	default:
		return;
	}
}

namespace KaijuBot
{
	double GapTo(const FBotReach& Size, const FVector2D& Middle, double Yaw, const FVector2D& From)
	{
		const FVector2D Ahead = FVector2D(1.0, 0.0).GetRotated(Yaw);
		return FVector2D::Distance(From, FMath::ClosestPointOnSegment2D(From, Middle - Ahead * Size.Back, Middle + Ahead * Size.Front)) - Size.Radius;
	}

	bool WouldLand(const FBotSight& Sight, double Reach, double Arc, double After, double Misjudged)
	{
		// Someone fast can always turn away, so it counts on only part of the way.
		const FVector2D Then = Sight.Rival.At + Sight.Rival.Velocity * After * 0.85;
		return GapTo(Sight.RivalReach, Then, Sight.Rival.Yaw, Sight.Me.At) + Misjudged < Reach && FThought::Turn(Then - Sight.Me.At, Sight.Me.Yaw) < Arc;
	}

	const TCHAR* LevelWord(int32 Level)
	{
		static const TCHAR* Words[] = { TEXT("Gentle"), TEXT("Easy"), TEXT("Fair"), TEXT("Hard"), TEXT("Merciless") };
		return Words[(FMath::Clamp(Level, Easiest, Hardest) - Easiest) / 2];
	}

	FBotSkill Blend(const FBotSkill& From, const FBotSkill& To, float Share)
	{
		FBotSkill Out;
		for (float FBotSkill::* Number : { &FBotSkill::Reaction, &FBotSkill::Bold, &FBotSkill::Rest, &FBotSkill::Answers, &FBotSkill::Dodges, &FBotSkill::Cunning, &FBotSkill::Misjudges,
			&FBotSkill::Mashing })
		{
			Out.*Number = FMath::Lerp(From.*Number, To.*Number, Share);
		}
		return Out;
	}

	FBotOrders Think(const FBotSkill& Skill, FBotMind& Mind, const FBotSight& Sight, bool bGolem)
	{
		FThought Now { Skill, Mind, Sight, bGolem };
		Now.Remember();
		if (!Now.Helpless() && !Now.DodgeFall() && !Now.Answer())
		{
			bGolem ? Now.Golem() : Now.Fenrir();
		}
		if (Mind.Pressing)
		{
			Now.Orders.Hold(*Mind.Pressing);
		}
		return Now.Orders;
	}
}
