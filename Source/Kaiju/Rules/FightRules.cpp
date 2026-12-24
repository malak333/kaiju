#include "Rules/FightRules.h"
#include "Rules/HitRules.h"

namespace
{
	/** A press this much too early still counts. The next blow of a chain can be asked for at any time during this one. */
	constexpr double PressMemory = 0.25;
	/** Below this ratio of launch strength, a light hit is too weak to break into the victim's own light attack. */
	constexpr double BreaksLight = 0.75;
	/** Someone who just got up is only pushed, and no faster than this. */
	constexpr double SafePush = 10.0;
	/** Nobody slides forever. */
	constexpr double LongestSlide = 2.5;
	constexpr double ShoveEnds = 1.0;
}

const FMonsterStrike* FMonsterFight::Strike(const FMonsterFightStats& Stats) const
{
	const TArray<FMonsterStrike>& Strikes = Stats.Strikes(Attack);
	return State == EMonsterState::Attacking && Strikes.IsValidIndex(StrikeIndex) ? &Strikes[StrikeIndex] : nullptr;
}

FFighter FMonsterFight::Snapshot(const FMonsterFightStats& Stats, double Mass, int32 Gear) const
{
	FFighter Fighter;
	Fighter.Mass = Mass;
	Fighter.State = State;
	Fighter.Attack = Attack;
	Fighter.bSafe = SafeTime > 0.0;
	Fighter.Gear = Gear;
	if (const FMonsterStrike* Current = Strike(Stats))
	{
		Fighter.Gear = FMath::Max(Gear, RunGear);
		Fighter.bCommitted = StrikeTime < Current->WindUp + Current->Active;
	}
	return Fighter;
}

void FMonsterFight::Press(EStrikeClass Class, double Speed, int32 Gear)
{
	if (State == EMonsterState::Free && Pause <= 0.0)
	{
		Begin(Class, 0, 0.0, Speed, Gear);
		return;
	}
	if (State == EMonsterState::Pinned)
	{
		++Mashed;
		return;
	}
	Waiting = Class;
	WaitingFor = 0.0;
}

double FMonsterFight::SpendPause(double Dt)
{
	const double Spent = FMath::Min(Pause, Dt);
	Pause -= Spent;
	return Dt - Spent;
}

void FMonsterFight::Begin(EStrikeClass Class, int32 Index, double Time, double Speed, int32 Gear)
{
	State = EMonsterState::Attacking;
	Attack = Class;
	StrikeIndex = Index;
	StrikeTime = Time;
	RunSpeed = Speed;
	RunGear = Gear;
	Struck.Reset();
	Waiting.Reset();
}

void FMonsterFight::BeFree()
{
	State = EMonsterState::Free;
	StateTime = 0.0;
}

void FMonsterFight::Advance(const FMonsterFightStats& Stats, double Speed, int32 Gear, bool bOnGround, double Dt)
{
	SafeTime = FMath::Max(0.0, SafeTime - Dt);
	CrushSafeTime = FMath::Max(0.0, CrushSafeTime - Dt);
	WaitingFor += Dt;
	if (WaitingFor > PressMemory && !ChainWaits(Stats))
	{
		Waiting.Reset();
	}

	switch (State)
	{
	case EMonsterState::Free:
		break;

	case EMonsterState::Attacking:
	{
		const FMonsterStrike* Current = Strike(Stats);
		if (!Current)
		{
			BeFree();
			break;
		}
		const double Before = StrikeTime;
		StrikeTime += Dt;
		RunSpeed = FMath::Max(RunSpeed, Speed);
		RunGear = FMath::Max(RunGear, Gear);
		// Counts any part of the step that falls inside the blow, so it lands the same at every frame rate.
		bStriking |= Before < Current->WindUp + Current->Active && StrikeTime >= Current->WindUp;
		bWave |= Current->WaveRadius > 0.f && Before < Current->WindUp && StrikeTime >= Current->WindUp;

		const double Over = StrikeTime - Current->Length();
		// On a very long step the blow has to be dealt before the strike may end.
		if (Over >= 0.0 && !bStriking)
		{
			if (ChainWaits(Stats))
			{
				Begin(Attack, StrikeIndex + 1, FMath::Min(Over, Stats.Strikes(Attack)[StrikeIndex + 1].WindUp * 0.5), Speed, Gear);
			}
			else
			{
				BeFree();
			}
		}
		break;
	}

	case EMonsterState::Flinching:
		StateTime -= Dt;
		if (StateTime <= 0.0)
		{
			BeFree();
		}
		break;

	case EMonsterState::Shoved:
		StateTime -= Dt;
		if (Speed <= ShoveEnds && StateTime <= 0.0)
		{
			BeFree();
		}
		break;

	case EMonsterState::Launched:
		if (bTouchedDown && bOnGround)
		{
			StateTime += Dt;
			if (Speed <= Stats.StandUpSpeed || StateTime >= LongestSlide)
			{
				State = EMonsterState::GettingUp;
				StateTime = Stats.GetUpTime;
			}
		}
		break;

	case EMonsterState::GettingUp:
		StateTime -= Dt;
		if (StateTime <= 0.0)
		{
			BeFree();
			SafeTime = Stats.SafeTime;
		}
		break;

	case EMonsterState::Fallen:
		StateTime += Dt;
		Waiting.Reset();
		break;

	case EMonsterState::Pinned:
		StateTime -= Dt + Mashed * Stats.MashGain;
		Mashed = 0;
		if (StateTime <= 0.0)
		{
			State = EMonsterState::GettingUp;
			StateTime = Stats.GetUpTime;
			CrushSafeTime = Stats.GetUpTime + Stats.CrushSafeTime;
		}
		break;
	}

	if (State == EMonsterState::Free && Waiting.IsSet())
	{
		Begin(Waiting.GetValue(), 0, 0.0, Speed, Gear);
	}
}

bool FMonsterFight::Pin(const FMonsterFightStats& Stats)
{
	if (CrushSafeTime > 0.0 || State == EMonsterState::Pinned || State == EMonsterState::Fallen)
	{
		return false;
	}
	State = EMonsterState::Pinned;
	StateTime = Stats.PinTime;
	Mashed = 0;
	bStriking = false;
	bWave = false;
	Waiting.Reset();
	return true;
}

void FMonsterFight::Fall()
{
	State = EMonsterState::Fallen;
	StateTime = 0.0;
	Pause = 0.0;
	bStriking = false;
	bWave = false;
	Waiting.Reset();
}

void FMonsterFight::Rise(const FMonsterFightStats& Stats)
{
	if (State == EMonsterState::Fallen)
	{
		State = EMonsterState::GettingUp;
		StateTime = Stats.GetUpTime;
		CrushSafeTime = Stats.GetUpTime + Stats.CrushSafeTime;
	}
}

bool FMonsterFight::ChainWaits(const FMonsterFightStats& Stats) const
{
	return State == EMonsterState::Attacking && Waiting == Attack && Stats.Strikes(Attack).IsValidIndex(StrikeIndex + 1);
}

double FMonsterFight::Owed(const FMonsterFightStats& Stats) const
{
	if (State == EMonsterState::Flinching || State == EMonsterState::Shoved)
	{
		return FMath::Max(0.0, StateTime);
	}
	const FMonsterStrike* Current = Strike(Stats);
	return Current && StrikeTime >= Current->WindUp + Current->Active ? FMath::Max(0.0, Current->Length() - StrikeTime) : 0.0;
}

void FMonsterFight::TakeHit(const FMonsterFightStats& Stats, const FStrikeOutcome& Outcome)
{
	// Being hit while open must never set a monster free sooner than being left alone.
	const double StillOpen = Owed(Stats);
	switch (Outcome.Reaction)
	{
	case EHitReaction::None:
		return;
	case EHitReaction::Flinch:
		// A flinch doesn't stop a shove that is still going on.
		State = State == EMonsterState::Shoved ? EMonsterState::Shoved : EMonsterState::Flinching;
		StateTime = FMath::Max(Outcome.FlinchTime, StillOpen);
		break;
	case EHitReaction::Shove:
		State = EMonsterState::Shoved;
		StateTime = StillOpen;
		break;
	case EHitReaction::Launch:
		State = EMonsterState::Launched;
		StateTime = 0.0;
		bTouchedDown = false;
		break;
	}
	bStriking = false;
	bWave = false;
	Waiting.Reset();
}

namespace KaijuRules
{
	FStrikeOutcome ResolveStrike(const FFighter& Attacker, const FFighter& Victim, const FMonsterStrike& Strike, double Speed, const FVector2D& Direction)
	{
		const bool bHeavy = Attacker.Attack == EStrikeClass::Heavy;
		FStrikeOutcome Outcome;
		Outcome.Damage = Strike.DamageAt(Attacker.Gear);
		Outcome.Pause = HitPause(Outcome.Damage);
		Outcome.bDropsGears = bHeavy;

		// Someone already flying or getting up is hurt, but never juggled.
		if (Victim.State == EMonsterState::Launched || Victim.State == EMonsterState::GettingUp || Victim.State == EMonsterState::Pinned
			|| Victim.State == EMonsterState::Fallen)
		{
			return Outcome;
		}

		const double Launch = LaunchSpeed(Speed, Attacker.Mass, Victim.Mass);
		const double Strength = LaunchSpeed(1.f, Attacker.Mass, Victim.Mass);
		if (!bHeavy && Victim.State == EMonsterState::Attacking && Victim.bCommitted
			&& (Victim.Attack == EStrikeClass::Heavy || Strength < BreaksLight))
		{
			return Outcome;
		}

		const FVector Along(Direction.GetSafeNormal(), 0.0);
		const bool bLaunches = Strike.LaunchFromGear >= 0 && Attacker.Gear >= Strike.LaunchFromGear;
		if (bLaunches && !Victim.bSafe)
		{
			const double Angle = FMath::DegreesToRadians(Strike.LaunchAngle);
			Outcome.Reaction = EHitReaction::Launch;
			Outcome.Velocity = (Along * FMath::Cos(Angle) + FVector::UpVector * FMath::Sin(Angle)) * Launch;
		}
		else if (bLaunches || Strike.bShoves)
		{
			Outcome.Reaction = EHitReaction::Shove;
			Outcome.Velocity = Along * (Victim.bSafe ? FMath::Min(Launch, SafePush) : Launch);
		}
		else
		{
			Outcome.Reaction = EHitReaction::Flinch;
			Outcome.FlinchTime = Strike.FlinchTime * Strength;
		}
		return Outcome;
	}

	bool Reaches(const FMonsterStrike& Strike, const FVector2D& ToVictim, double Facing, double VictimRadius)
	{
		const double Distance = ToVictim.Size();
		if (Distance - VictimRadius > Strike.Reach)
		{
			return false;
		}
		// Up close a wide body covers more of the arc.
		const double Width = Distance > VictimRadius ? FMath::RadiansToDegrees(FMath::Asin(VictimRadius / Distance)) : 180.0;
		const double Towards = FMath::RadiansToDegrees(FMath::Atan2(ToVictim.Y, ToVictim.X));
		return FMath::Abs(FMath::FindDeltaAngleDegrees(Facing, Towards)) <= Strike.HalfArc + Width;
	}

	bool ReachesBody(const FMonsterStrike& Strike, const FVector2D& ToTail, const FVector2D& ToFront, double Facing, double VictimRadius)
	{
		// The nearest point can be out of the arc while another part is right in front.
		constexpr int32 Parts = 8;
		bool bAny = Reaches(Strike, FMath::ClosestPointOnSegment2D(FVector2D::ZeroVector, ToTail, ToFront), Facing, VictimRadius);
		for (int32 I = 0; I <= Parts && !bAny; ++I)
		{
			bAny = Reaches(Strike, FMath::Lerp(ToTail, ToFront, (double)I / Parts), Facing, VictimRadius);
		}
		return bAny;
	}
}
