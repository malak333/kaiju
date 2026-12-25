#include "Rules/MoveRules.h"

namespace
{
	/** A stick pushed less than this is at rest. */
	constexpr double StickDeadZone = 0.1;
	/** Gears only fill with the stick pushed at least this far, and while running this close to straight. */
	constexpr double GearStick = 0.6;
	constexpr double GearStraight = 40.0;
	/** Below this speed a sharp turn costs nothing, but gears run down: standing against a wall is not sprinting. */
	constexpr double RunningSpeed = 15.0;
	constexpr double UnchainedPush = 2.0;
	/** m/s lost each second by a boulder that is pulled back */
	constexpr double RollBrake = 16.0;
	/** Times its turn rate, when it swings clear of a wall */
	constexpr double SwingShare = 1.25;
	/** Share of the way off a wall that leads straight away from it, at the least */
	constexpr double ClearOfWall = 0.35;

	double Approach(double From, double To, double Step)
	{
		return From < To ? FMath::Min(To, From + Step) : FMath::Max(To, From - Step);
	}

	void StepTurn(FMonsterMoveState& State, const FMonsterMoveStats& Stats, double Off, double Share, double Dt)
	{
		const double Rate = KaijuRules::TurnRate(Stats, State.Velocity.Size()) * Share;
		const double Ease = Rate / Stats.TurnEase;
		// Never turn faster than can be stopped in the angle that is left.
		const double Goal = FMath::Sign(Off) * FMath::Min(Rate, FMath::Sqrt(2.0 * Ease * FMath::Abs(Off)));
		State.YawRate = FMath::Clamp(Approach(State.YawRate, Goal, Ease * Dt), -Rate, Rate);

		const double Step = State.YawRate * Dt;
		const bool bArrives = Step * Off >= 0.0 && FMath::Abs(Step) >= FMath::Abs(Off);
		State.Yaw = FRotator::NormalizeAxis(State.Yaw + (bArrives ? Off : Step));
	}

	void DropGears(FMonsterMoveState& State, int32 To)
	{
		if (To < State.Gear)
		{
			State.Gear = FMath::Max(To, 0);
			State.GearFill = 0.0;
		}
	}

	void StepGears(FMonsterMoveState& State, const FMonsterMoveStats& Stats, const FMonsterMoveInput& Input, double Push, double Off, double Dt)
	{
		if (Stats.TopGear() <= 0)
		{
			return;
		}
		if (Input.bUnchained)
		{
			State.Gear = Stats.TopGear();
			State.GearFill = State.SharpTurnFor = State.CoastFor = 0.0;
			return;
		}
		if (Input.bOnRubble)
		{
			DropGears(State, 0);
			State.GearFill = 0.0;
			return;
		}

		const double Speed = State.Velocity.Size();
		State.SharpTurnRest = FMath::Max(0.0, State.SharpTurnRest - Dt);
		if (State.Gear > 0 && Speed > RunningSpeed && FMath::Abs(Off) > Stats.SharpTurn)
		{
			State.SharpTurnFor += Dt;
			if (State.SharpTurnFor >= Stats.SharpTurnTime && State.SharpTurnRest <= 0.0)
			{
				DropGears(State, State.Gear - 1);
				State.SharpTurnRest = Stats.SharpTurnRest;
				State.SharpTurnFor = 0.0;
			}
		}
		else
		{
			State.SharpTurnFor = 0.0;
		}

		if (Input.bSprint && Push > GearStick && (State.Gear == 0 || Speed >= RunningSpeed))
		{
			State.CoastFor = 0.0;
			if (State.Gear < Stats.TopGear() && FMath::Abs(Off) < GearStraight && Speed >= Stats.GearSpeeds[State.Gear] * Stats.GearNeeds)
			{
				State.GearFill += Dt / Stats.GearFillTimes[State.Gear];
				if (State.GearFill >= 1.0)
				{
					++State.Gear;
					State.GearFill = 0.0;
				}
			}
			return;
		}

		State.GearFill = FMath::Max(0.0, State.GearFill - Dt);
		State.CoastFor += Dt;
		if (State.CoastFor >= Stats.CoastTime)
		{
			DropGears(State, State.Gear - 1);
			State.CoastFor = 0.0;
		}
	}
}

namespace KaijuRules
{
	double TurnRate(const FMonsterMoveStats& Stats, double Speed)
	{
		return FMath::Lerp<double>(Stats.TurnRateStanding, Stats.TurnRateAtTop, FMath::Clamp(Speed / Stats.TopSpeed(), 0.0, 1.0));
	}

	void StepMove(FMonsterMoveState& State, const FMonsterMoveStats& Stats, const FMonsterMoveInput& Input, double Dt)
	{
		const double Push = FMath::Min(Input.Stick.Size(), 1.0);
		const bool bPushing = Push > StickDeadZone;
		const bool bSwings = !Input.Swing.IsZero();
		const FVector2D& Goal = bSwings ? Input.Swing : Input.Stick;
		const double Wanted = bPushing || bSwings ? FMath::RadiansToDegrees(FMath::Atan2(Goal.Y, Goal.X)) : State.Yaw;
		const double Off = FMath::FindDeltaAngleDegrees(State.Yaw, Wanted);
		if (bSwings)
		{
			const double Before = State.Yaw;
			StepTurn(State, Stats, Off, SwingShare, Dt);
			State.Velocity = State.Velocity.GetRotated(FMath::FindDeltaAngleDegrees(Before, State.Yaw));
		}
		else if (bPushing)
		{
			StepTurn(State, Stats, Off, FMath::Max(Input.TurnShare, 0.001), Dt);
		}
		else
		{
			State.YawRate = 0.0;
		}

		const double Heading = FMath::DegreesToRadians(State.Yaw);
		const FVector2D Forward(FMath::Cos(Heading), FMath::Sin(Heading));
		const FVector2D Right(-Forward.Y, Forward.X);
		double Ahead = State.Velocity | Forward;
		double Side = State.Velocity | Right;

		// Facing away from where it wants to go, it has to slow down and come round first.
		const double Facing = bSwings ? 1.0 : FMath::Cos(FMath::DegreesToRadians(FMath::FindDeltaAngleDegrees(State.Yaw, Wanted)));
		const double Aligned = FMath::Clamp((Facing + 0.35) / 1.35, 0.0, 1.0);
		const double Top = Input.bSprint ? Stats.GearSpeeds[State.Gear] : Stats.WalkSpeed;
		const double Target = bPushing ? Top * Push * Aligned * Input.SpeedShare : 0.0;

		const double Accel = Stats.Acceleration() * (Input.bUnchained ? UnchainedPush : 1.0);
		const double Brake = Stats.Braking() * Input.Firmness;
		Ahead = Approach(Ahead, Target, (Ahead < 0.0 || Ahead > Target ? Brake : Accel) * Dt);
		Side = Approach(Side * FMath::Exp(-Stats.Grip * Dt), 0.0, Brake * 0.25 * Dt);
		State.Velocity = Forward * Ahead + Right * Side;

		StepGears(State, Stats, Input, Push, bPushing ? Off : 0.0, Dt);
	}

	void StepRoll(FMonsterMoveState& State, const FVector2D& Stick, double TopSpeed, double Push, double Rate, double Dt)
	{
		double Speed = State.Velocity.Size();
		const bool bPushing = Stick.Size() > StickDeadZone;
		const double Off = bPushing ? FMath::FindDeltaAngleDegrees(State.Yaw, FMath::RadiansToDegrees(FMath::Atan2(Stick.Y, Stick.X))) : 0.0;
		const bool bPullsBack = FMath::Abs(Off) > 120.0;
		State.YawRate = bPushing ? FMath::Clamp(Off / FMath::Max(Dt, 1e-6), -Rate, Rate) : 0.0;
		State.Yaw = FRotator::NormalizeAxis(State.Yaw + State.YawRate * Dt);
		Speed = bPullsBack ? Approach(Speed, 0.0, RollBrake * Dt) : Approach(Speed, TopSpeed, Push * Dt);
		const double Heading = FMath::DegreesToRadians(State.Yaw);
		State.Velocity = FVector2D(FMath::Cos(Heading), FMath::Sin(Heading)) * Speed;
	}

	FVector2D KickWay(const FVector2D& Coming, const FVector2D& Stick, const FVector2D& Normal)
	{
		const FVector2D In = Coming.GetSafeNormal();
		FVector2D Way = Stick.Size() > StickDeadZone ? Stick.GetSafeNormal() : In - Normal * 2.0 * FMath::Min(0.0, In | Normal);
		if ((Way | Normal) < ClearOfWall)
		{
			FVector2D Along = Way - Normal * (Way | Normal);
			// Straight at the wall there is no side to choose, so it goes straight back.
			Along = Along.Size() > 0.05 ? Along.GetSafeNormal() * FMath::Sqrt(1.0 - FMath::Square(ClearOfWall)) : FVector2D::ZeroVector;
			Way = Along + Normal * ClearOfWall;
		}
		return Way.GetSafeNormal();
	}

	double SwingRoom(const FMonsterMoveStats& Stats, double Speed, double In)
	{
		const double Radius = Speed / FMath::DegreesToRadians(TurnRate(Stats, Speed) * SwingShare);
		return Radius * (1.0 - FMath::Sqrt(FMath::Max(0.0, 1.0 - In * In))) + Speed * In * Stats.TurnEase * 0.5;
	}

	FVector2D AlongWall(const FVector2D& Going, const FVector2D& Stick, const FVector2D& Normal)
	{
		const FVector2D Along(-Normal.Y, Normal.X);
		const double Side = Going | Along;
		return (FMath::Abs(Side) > 0.05 ? Side : Stick | Along) < 0.0 ? -Along : Along;
	}

	FVector2D StickBesideWall(const FVector2D& Stick, const FVector2D& Going, const FVector2D& Normal)
	{
		const double Push = Stick.Size(), In = -(Stick | Normal);
		if (In <= 0.0)
		{
			return Stick;
		}
		return (Stick | Going) < -0.3 * Push ? Stick + Normal * In * 2.0 : AlongWall(Going, Stick, Normal) * Push;
	}

	double HelpAim(double Yaw, const FVector2D& ToTarget, double Help)
	{
		const double Off = FMath::FindDeltaAngleDegrees(Yaw, FMath::RadiansToDegrees(FMath::Atan2(ToTarget.Y, ToTarget.X)));
		return FMath::Abs(Off) <= Help ? FRotator::NormalizeAxis(Yaw + Off) : Yaw;
	}
}
