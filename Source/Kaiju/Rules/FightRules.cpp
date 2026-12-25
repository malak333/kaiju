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
	/** Whoever is beaten lies still once it slides slower than this. Its legs give way a moment after they have touched down. m/s and seconds */
	constexpr double RestSpeed = 2.0;
	constexpr double SettleTime = 0.35;
	constexpr double ShoveEnds = 1.0;
	/** Seconds that a tapped button still holds a move, and how slow a roll may get before it is over. */
	constexpr double ShortestBrace = 0.1;
	constexpr double ShortestDrag = 0.35;
	constexpr double ShortestRoll = 0.6;
	constexpr double SlowestRoll = 7.0;
	/** A boulder that comes back hits the same rival again after this long. */
	constexpr double RollsAgain = 1.5;
	/** A blow from further round than this comes from behind, in degrees off straight ahead. */
	constexpr double FromBehind = 120.0;
	/** A Pounce pins whoever weighs up to this many times as much. */
	constexpr double PinsUpTo = 1.5;
	/** Damage that goes by speed is at its lowest at this share of full speed. */
	constexpr double SlowestShare = 0.35;
}

double FMonsterStrike::DamageAt(int32 Gear, double AtSpeed) const
{
	if (FullSpeed <= 0.f)
	{
		return DamageAt(Gear);
	}
	const double Share = FMath::Clamp((AtSpeed / FullSpeed - SlowestShare) / (1.0 - SlowestShare), 0.0, 1.0);
	return FMath::Lerp((double)Damage[0], (double)Damage.Last(), Share);
}

TConstArrayView<FMonsterStrike> FMonsterFightStats::Strikes(EMonsterMove Move) const
{
	const FMonsterSpecial* One = Special(Move);
	return One ? MakeArrayView(&One->Strike, 1) : Move == EMonsterMove::Light ? MakeArrayView(Light) : MakeArrayView(Heavy);
}

const FMonsterSpecial* FMonsterFightStats::Special(EMonsterMove Move) const
{
	switch (Move)
	{
	case EMonsterMove::Guard: return &Guard;
	case EMonsterMove::Grab: return &Grab;
	case EMonsterMove::Travel: return &Travel;
	case EMonsterMove::Signature: return &Signature;
	case EMonsterMove::Ultimate: return &Ultimate;
	default: return nullptr;
	}
}

const FMonsterStrike* FMonsterFight::Strike(const FMonsterFightStats& Stats) const
{
	const TConstArrayView<FMonsterStrike> Strikes = Stats.Strikes(Move);
	return IsBusy() && Strikes.IsValidIndex(StrikeIndex) ? &Strikes[StrikeIndex] : nullptr;
}

const FMonsterSpecial* FMonsterFight::Doing(const FMonsterFightStats& Stats, EMoveKind Kind) const
{
	return IsBusy() && Stats.KindOf(Move) == Kind ? Stats.Special(Move) : nullptr;
}

FFighter FMonsterFight::Snapshot(const FMonsterFightStats& Stats, double Mass, int32 Gear) const
{
	FFighter Fighter;
	Fighter.Mass = Mass;
	Fighter.State = State;
	Fighter.Attack = Attack;
	Fighter.bSafe = SafeTime > 0.0;
	Fighter.bPinSafe = CrushSafeTime > 0.0;
	Fighter.bStaggerSafe = StaggerSafeTime > 0.0;
	Fighter.WeakBack = Stats.WeakBack;
	Fighter.Brace = Stats.Brace;
	Fighter.Gear = Gear;
	if (const FMonsterStrike* Current = Strike(Stats))
	{
		const FMonsterSpecial* Hop = Doing(Stats, EMoveKind::Sidestep);
		Fighter.Gear = FMath::Max(Gear, RunGear);
		Fighter.bCommitted = (!Stats.Special(Move) || Current->bArmoured) && StrikeTime < Current->WindUp + Current->Active + (bHolding ? 0.001 : 0.0);
		Fighter.bBraced = Doing(Stats, EMoveKind::Brace) && bHolding;
		Fighter.bGone = Hop && bHolding && HoldTime < Hop->Lasts;
		Fighter.Might = Fighter.Force = 1.0 + Current->ChargeBonus * Charge;
	}
	return Fighter;
}

bool FMonsterFight::MayStart(const FMonsterFightStats& Stats, EMonsterMove Button) const
{
	if (Pause > 0.0)
	{
		return false;
	}
	// Out of a brace anything starts at once, and out of the end of a light blow the feet can still save it.
	const FMonsterStrike* Current = Strike(Stats);
	const bool bOpensBrace = Button != Move && Doing(Stats, EMoveKind::Brace) && bHolding;
	const bool bSavesItself = Button == EMonsterMove::Guard && Current && Move == EMonsterMove::Light && !bStriking && StrikeTime >= Current->WindUp + Current->Active;
	return State == EMonsterState::Free || bOpensBrace || bSavesItself;
}

void FMonsterFight::Press(const FMonsterFightStats& Stats, EMonsterMove Button, const FFightSenses& Now)
{
	Down |= 1u << (int32)Button;
	if (State == EMonsterState::Pinned || State == EMonsterState::Held)
	{
		++Mashed;
		return;
	}
	if (Button == Move && Doing(Stats, EMoveKind::Roll))
	{
		bStop |= bHolding;
		return;
	}
	if (Cooldowns[(int32)Button] > PressMemory)
	{
		News.Emplace(Button, EMoveNews::TooSoon);
		return;
	}
	if (MayStart(Stats, Button) && Cooldowns[(int32)Button] <= 0.0)
	{
		Try(Stats, Button, Now);
		return;
	}
	Waiting = Button;
	WaitingFor = 0.0;
}

void FMonsterFight::Release(EMonsterMove Button)
{
	Down &= ~(1u << (int32)Button);
}

double FMonsterFight::SpendPause(double Dt)
{
	const double Spent = FMath::Min(Pause, Dt);
	Pause -= Spent;
	return Dt - Spent;
}

TOptional<EMoveNews> FMonsterFight::Refuses(const FMonsterFightStats& Stats, EMonsterMove Wanted, const FFightSenses& Now) const
{
	if (Wanted == EMonsterMove::Ultimate && Now.Ultimate < 1.0)
	{
		return EMoveNews::NeedsMeter;
	}
	if (Stats.KindOf(Wanted) == EMoveKind::Rebuild && !(Now.bPile && Now.bWounded))
	{
		return Now.bPile ? EMoveNews::NeedsWounds : EMoveNews::NeedsRubble;
	}
	return {};
}

void FMonsterFight::Try(const FMonsterFightStats& Stats, EMonsterMove Wanted, const FFightSenses& Now)
{
	if (const TOptional<EMoveNews> Why = Refuses(Stats, Wanted, Now))
	{
		News.Emplace(Wanted, Why.GetValue());
		Waiting.Reset();
		return;
	}
	if (IsBusy())
	{
		DropMove(&Stats);
	}
	Begin(Stats, Wanted, 0, 0.0, Now);
}

void FMonsterFight::Begin(const FMonsterFightStats& Stats, EMonsterMove Wanted, int32 Index, double Time, const FFightSenses& Now)
{
	Move = Wanted;
	Attack = Move == EMonsterMove::Light ? EStrikeClass::Light : EStrikeClass::Heavy;
	StrikeIndex = Index;
	StrikeTime = Time;
	bHolding = bHeld = bStop = bConnected = false;
	HoldTime = Charge = 0.0;
	RunSpeed = Now.Speed;
	RunGear = Now.Gear;
	Struck.Reset();
	Waiting.Reset();
	bBegins = true;
	bGoes = bThrows = false;
	switch (Stats.KindOf(Move))
	{
	case EMoveKind::Brace:
	case EMoveKind::Sidestep:
	case EMoveKind::WallKick:
	case EMoveKind::Rebuild:
	case EMoveKind::Unchained:
		State = EMonsterState::Acting;
		break;
	default:
		State = EMonsterState::Attacking;
		break;
	}
	Tell(EMoveNews::Begins);
}

void FMonsterFight::DropMove(const FMonsterFightStats* Stats)
{
	const FMonsterSpecial* Special = Stats && IsBusy() ? Stats->Special(Move) : nullptr;
	// A hop that was knocked out of her before it took her anywhere may be tried again at once. Otherwise whoever only swings his fists
	// could keep her on the spot for ever.
	const bool bStillThere = Special && Special->Kind == EMoveKind::Sidestep && !bHeld && StrikeTime < Special->Strike.WindUp;
	if (Special && !bStillThere)
	{
		Cooldowns[(int32)Move] = Special->Cooldown;
	}
	bHolding = bStriking = bWave = bBegins = bGoes = bThrows = false;
	Waiting.Reset();
}

void FMonsterFight::BeFree()
{
	State = EMonsterState::Free;
	StateTime = 0.0;
	bHolding = false;
}

bool FMonsterFight::StaysHeld(const FMonsterFightStats& Stats, const FMonsterStrike& Current, const FFightSenses& Now) const
{
	const bool bButton = IsPressed(Move);
	const bool bInTime = HoldTime < Current.Hold;
	if (Current.ChargeBonus > 0.f)
	{
		return bButton && bInTime;
	}
	switch (Stats.KindOf(Move))
	{
	case EMoveKind::Brace:
		// A tap still plants the feet for a moment.
		return bButton || HoldTime < ShortestBrace;
	case EMoveKind::Sidestep:
	case EMoveKind::WallKick:
	case EMoveKind::Pounce:
		return !Now.bOnGround && bInTime && !bStop;
	case EMoveKind::Drag:
		return (bButton || HoldTime < ShortestDrag) && bInTime && !bStop;
	case EMoveKind::Roll:
		return bInTime && !bStop && (Now.Speed > SlowestRoll || HoldTime < ShortestRoll);
	default:
		return bInTime && !bStop;
	}
}

void FMonsterFight::LetGo(const FMonsterFightStats& Stats, const FMonsterStrike& Current)
{
	bHolding = false;
	Charge = Current.ChargeBonus > 0.f ? FMath::Clamp(HoldTime / Current.Hold, 0.0, 1.0) : 0.0;
	const EMoveKind Kind = Stats.KindOf(Move);
	if (Kind == EMoveKind::Hurl || Kind == EMoveKind::Drag)
	{
		bThrows = true;
		Tell(EMoveNews::Throws);
	}
	else if (Kind == EMoveKind::Pounce && !bConnected)
	{
		Tell(EMoveNews::Misses);
		Stagger(Stats.Special(Move)->OpenTime);
	}
}

void FMonsterFight::AdvanceMove(const FMonsterFightStats& Stats, const FFightSenses& Now, double Dt)
{
	const FMonsterStrike* Current = Strike(Stats);
	if (!Current)
	{
		BeFree();
		return;
	}
	const EMoveKind Kind = Stats.KindOf(Move);
	if (bHolding)
	{
		HoldTime += Dt;
		// A boulder or a leap hits for as long as it is on its way, and a boulder that comes back hits again.
		bStriking |= Kind == EMoveKind::Roll || (Kind == EMoveKind::Pounce && !bConnected);
		if (Kind == EMoveKind::Roll && FMath::Fmod(HoldTime, RollsAgain) < Dt)
		{
			Struck.Reset();
		}
		if (StaysHeld(Stats, *Current, Now))
		{
			return;
		}
		LetGo(Stats, *Current);
		Dt = 0.0;
		if (!IsBusy())
		{
			return;
		}
	}

	const double Before = StrikeTime;
	StrikeTime += Dt;
	RunSpeed = FMath::Max(RunSpeed, Now.Speed);
	RunGear = FMath::Max(RunGear, Now.Gear);
	const double Stop = Current->HoldsAt();
	const bool bGrips = Kind == EMoveKind::Hurl || Kind == EMoveKind::Drag;
	if (Current->Hold > 0.f && !bHeld && !bGrips && StrikeTime >= Stop)
	{
		bHeld = true;
		HoldTime = StrikeTime - Stop;
		if (Current->ChargeBonus <= 0.f || IsPressed(Move))
		{
			bHolding = true;
			StrikeTime = Stop;
		}
	}

	// Counts any part of the step that falls inside the blow, so it lands the same at every frame rate.
	const bool bBlow = State == EMonsterState::Attacking && Before < Current->WindUp + Current->Active && StrikeTime >= Current->WindUp;
	bStriking |= bBlow;
	if (Before < Current->WindUp && StrikeTime >= Current->WindUp)
	{
		bGoes = true;
		bWave |= Current->WaveRadius > 0.f;
		Tell(EMoveNews::Goes);
	}

	const double Over = StrikeTime - Current->Length();
	// On a very long step the blow has to be dealt before the strike may end.
	if (Over < 0.0 || bStriking || bHolding)
	{
		return;
	}
	if (ChainWaits(Stats))
	{
		Begin(Stats, Move, StrikeIndex + 1, FMath::Min(Over, Stats.Strikes(Move)[StrikeIndex + 1].WindUp * 0.5), Now);
		return;
	}
	Tell(EMoveNews::Ends);
	const TOptional<EMonsterMove> Next = Waiting;
	DropMove(&Stats);
	Waiting = Next;
	BeFree();
}

void FMonsterFight::Advance(const FMonsterFightStats& Stats, const FFightSenses& Now, double Dt)
{
	for (double* Timer : { &SafeTime, &CrushSafeTime, &GrabSafeTime, &StaggerSafeTime, &Unchained })
	{
		*Timer = FMath::Max(0.0, *Timer - Dt);
	}
	for (double& Timer : Cooldowns)
	{
		Timer = FMath::Max(0.0, Timer - Dt);
	}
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
	case EMonsterState::Acting:
		AdvanceMove(Stats, Now, Dt);
		break;

	case EMonsterState::Flinching:
	case EMonsterState::Staggered:
		StateTime -= Dt;
		if (StateTime <= 0.0)
		{
			BeFree();
		}
		break;

	case EMonsterState::Shoved:
		StateTime -= Dt;
		if (Now.Speed <= ShoveEnds && StateTime <= 0.0)
		{
			BeFree();
		}
		break;

	case EMonsterState::Launched:
		if (bTouchedDown && Now.bOnGround)
		{
			StateTime += Dt;
			const bool bSlidOut = bBeaten ? Now.Speed <= RestSpeed && GivesWay() : Now.Speed <= Stats.StandUpSpeed;
			if (bSlidOut || StateTime >= LongestSlide)
			{
				State = bBeaten ? EMonsterState::Fallen : EMonsterState::GettingUp;
				StateTime = bBeaten ? 0.0 : Stats.GetUpTime;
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

	case EMonsterState::Held:
		StateTime -= Dt + Mashed * Stats.MashGain;
		Mashed = 0;
		if (StateTime <= 0.0)
		{
			BeLetGo(Stats);
		}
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

	if (Waiting.IsSet() && MayStart(Stats, Waiting.GetValue()) && Cooldowns[(int32)Waiting.GetValue()] <= 0.0)
	{
		Try(Stats, Waiting.GetValue(), Now);
	}
	else if (State == EMonsterState::Free && IsPressed(EMonsterMove::Guard) && Stats.Guard.Kind == EMoveKind::Brace)
	{
		// Still holding the button: he plants himself again.
		Begin(Stats, EMonsterMove::Guard, 0, 0.0, Now);
	}
}

bool FMonsterFight::Pin(const FMonsterFightStats& Stats)
{
	if (CrushSafeTime > 0.0 || State == EMonsterState::Pinned || bBeaten)
	{
		return false;
	}
	if (IsBusy())
	{
		Tell(EMoveNews::Interrupted);
	}
	DropMove(&Stats);
	State = EMonsterState::Pinned;
	StateTime = Stats.PinTime;
	Mashed = 0;
	return true;
}

void FMonsterFight::Stagger(double Seconds)
{
	DropMove(nullptr);
	State = EMonsterState::Staggered;
	StateTime = Seconds;
}

bool FMonsterFight::CanBeGrabbed() const
{
	return !IsDown() && State != EMonsterState::Held && GrabSafeTime <= 0.0;
}

void FMonsterFight::BeHeld(double Seconds)
{
	if (IsBusy())
	{
		Tell(EMoveNews::Interrupted);
	}
	DropMove(nullptr);
	State = EMonsterState::Held;
	StateTime = Seconds;
	Mashed = 0;
}

void FMonsterFight::BeLetGo(const FMonsterFightStats& Stats)
{
	GrabSafeTime = Stats.GrabSafeTime;
	if (State == EMonsterState::Held)
	{
		BeFree();
	}
}

void FMonsterFight::Catch(const FMonsterFightStats& Stats)
{
	StrikeTime = Strike(Stats)->HoldsAt();
	HoldTime = 0.0;
	bHolding = bHeld = bConnected = true;
	bStriking = false;
	Tell(EMoveNews::Grabs);
}

bool FMonsterFight::IsGripping(const FMonsterFightStats& Stats) const
{
	return bHolding && (Doing(Stats, EMoveKind::Hurl) || Doing(Stats, EMoveKind::Drag));
}

void FMonsterFight::LoseGrip(double Open)
{
	Tell(EMoveNews::LosesGrip);
	Stagger(Open);
}

void FMonsterFight::Fall(bool bOnGround)
{
	DropMove(nullptr);
	Unchained = 0.0;
	bBeaten = true;
	if (State != EMonsterState::Launched)
	{
		State = bOnGround ? EMonsterState::Fallen : EMonsterState::Launched;
		StateTime = 0.0;
		Pause = 0.0;
		bTouchedDown = false;
	}
}

bool FMonsterFight::GivesWay() const
{
	return State == EMonsterState::Fallen || (State == EMonsterState::Launched && bBeaten && bTouchedDown && StateTime >= SettleTime);
}

void FMonsterFight::Rise(const FMonsterFightStats& Stats)
{
	// Should it still be in the air, it gets up like after any other throw.
	bBeaten = false;
	if (State == EMonsterState::Fallen)
	{
		State = EMonsterState::GettingUp;
		StateTime = Stats.GetUpTime;
		CrushSafeTime = Stats.GetUpTime + Stats.CrushSafeTime;
	}
}

void FMonsterFight::Halt()
{
	DropMove(nullptr);
	ReleaseAll();
	Unchained = 0.0;
	if (!IsDown())
	{
		BeFree();
	}
}

bool FMonsterFight::ChainWaits(const FMonsterFightStats& Stats) const
{
	return State == EMonsterState::Attacking && Waiting == Move && Stats.Strikes(Move).IsValidIndex(StrikeIndex + 1);
}

double FMonsterFight::Owed(const FMonsterFightStats& Stats) const
{
	if (State == EMonsterState::Flinching || State == EMonsterState::Shoved || State == EMonsterState::Staggered)
	{
		return FMath::Max(0.0, StateTime);
	}
	const FMonsterStrike* Current = Strike(Stats);
	return Current && !bHolding && StrikeTime >= Current->WindUp + Current->Active ? FMath::Max(0.0, Current->Length() - StrikeTime) : 0.0;
}

void FMonsterFight::TakeHit(const FMonsterFightStats& Stats, const FStrikeOutcome& Outcome)
{
	if (Outcome.Reaction == EHitReaction::None || Outcome.bBraced || Outcome.bDodged)
	{
		return;
	}
	// Being hit while open must never set a monster free sooner than being left alone.
	const double StillOpen = Owed(Stats);
	const bool bWasOpen = State == EMonsterState::Staggered;
	if (IsBusy())
	{
		Tell(EMoveNews::Interrupted);
	}
	DropMove(&Stats);
	switch (Outcome.Reaction)
	{
	case EHitReaction::Flinch:
		// A flinch doesn't stop a shove or a stagger that is still going on.
		State = State == EMonsterState::Shoved || bWasOpen ? State : EMonsterState::Flinching;
		StateTime = FMath::Max(Outcome.FlinchTime, StillOpen);
		break;
	case EHitReaction::Shove:
		State = bWasOpen ? State : EMonsterState::Shoved;
		StateTime = StillOpen;
		break;
	case EHitReaction::Stagger:
		State = EMonsterState::Staggered;
		StateTime = FMath::Max(Outcome.FlinchTime, StillOpen);
		StaggerSafeTime = StateTime + Stats.StaggerSafeTime;
		break;
	case EHitReaction::Pin:
		State = EMonsterState::Free;
		Pin(Stats);
		break;
	default:
		State = EMonsterState::Launched;
		StateTime = 0.0;
		bTouchedDown = false;
		break;
	}
}

namespace KaijuRules
{
	FStrikeOutcome ResolveStrike(const FFighter& Attacker, const FFighter& Victim, const FMonsterStrike& Strike, double Speed, const FVector2D& Direction)
	{
		const bool bHeavy = Attacker.Attack == EStrikeClass::Heavy;
		FStrikeOutcome Outcome;
		if (Victim.bGone)
		{
			Outcome.bDodged = true;
			return Outcome;
		}
		Outcome.Damage = Strike.DamageAt(Attacker.Gear, Speed) * Attacker.Might;
		Outcome.Pause = HitPause(Outcome.Damage);
		Outcome.bDropsGears = bHeavy;

		// Someone already flying or getting up is hurt, but never juggled. Someone in a rival's grip stays there.
		if (Victim.State == EMonsterState::Launched || Victim.State == EMonsterState::GettingUp || Victim.State == EMonsterState::Pinned
			|| Victim.State == EMonsterState::Fallen || Victim.State == EMonsterState::Held)
		{
			return Outcome;
		}

		double Launch = LaunchSpeed(Speed * Attacker.Force, Attacker.Mass, Victim.Mass);
		const double Strength = LaunchSpeed(1.f, Attacker.Mass, Victim.Mass);
		const FVector Along(Direction.GetSafeNormal(), 0.0);
		if (Victim.bBraced && FMath::Abs(Victim.OffFront) <= Victim.Brace.HalfArc)
		{
			Outcome.bBraced = true;
			Outcome.bDropsGears = false;
			Outcome.Damage *= bHeavy ? Victim.Brace.FromHeavy : Victim.Brace.FromLight;
			if (bHeavy)
			{
				Outcome.Reaction = EHitReaction::Shove;
				Outcome.Velocity = Along * FMath::Min(Launch * Victim.Brace.Shove, (double)Victim.Brace.Fastest);
			}
			if (bHeavy && Strike.RunningShare > 0.f)
			{
				Outcome.Backfire = Victim.Brace.OpenTime;
				Outcome.BackfireVelocity = -Along * Victim.Brace.Rebound;
			}
			return Outcome;
		}

		const bool bTrips = Victim.WeakBack > 0.0 && Strike.bTripsFromBehind && FMath::Abs(Victim.OffFront) >= FromBehind;
		const bool bPushesThrough = (Victim.State == EMonsterState::Attacking || Victim.State == EMonsterState::Acting) && Victim.bCommitted
			&& (Victim.Attack == EStrikeClass::Heavy || Strength < BreaksLight);
		if (!bHeavy && !bTrips && bPushesThrough)
		{
			return Outcome;
		}

		const bool bLaunches = bTrips || (Strike.LaunchFromGear >= 0 && Attacker.Gear >= Strike.LaunchFromGear);
		Launch = bTrips ? FMath::Max(Launch, Victim.WeakBack) : Launch;
		if (bLaunches && !Victim.bSafe)
		{
			const double Angle = FMath::DegreesToRadians(Strike.LaunchAngle);
			Outcome.Reaction = EHitReaction::Launch;
			Outcome.Velocity = (Along * FMath::Cos(Angle) + FVector::UpVector * FMath::Sin(Angle)) * Launch;
		}
		else if (Strike.StaggerTime > 0.f && !Victim.bSafe && !(Victim.Mass <= Attacker.Mass * PinsUpTo ? Victim.bPinSafe : Victim.bStaggerSafe))
		{
			Outcome.Reaction = Victim.Mass <= Attacker.Mass * PinsUpTo ? EHitReaction::Pin : EHitReaction::Stagger;
			Outcome.FlinchTime = Strike.StaggerTime;
			Outcome.Velocity = Along * Launch;
		}
		else if (bLaunches || Strike.bShoves || Strike.StaggerTime > 0.f)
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

	double OffFront(double Facing, const FVector2D& To)
	{
		return To.IsNearlyZero() ? 0.0 : FMath::Abs(FMath::FindDeltaAngleDegrees(Facing, FMath::RadiansToDegrees(FMath::Atan2(To.Y, To.X))));
	}

	double DragShare(const FMonsterSpecial& Special, double Mass, double RivalMass)
	{
		return 1.0 / (1.0 + Special.Drag * RivalMass / Mass);
	}

	double UltimateGain(const FMonsterFightStats& Stats, double Damage, bool bDealt)
	{
		return Damage * (bDealt ? 1.0 : (double)Stats.UltimateFromTaken) / FMath::Max(1.0, (double)Stats.UltimateNeeds);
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
