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

	double Approach(double From, double To, double Step)
	{
		return From < To ? FMath::Min(To, From + Step) : FMath::Max(To, From - Step);
	}

	void StepTurn(FMonsterMoveState& State, const FMonsterMoveStats& Stats, double Off, double Dt)
	{
		const double Rate = KaijuRules::TurnRate(Stats, State.Velocity.Size());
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
		const double Wanted = bPushing ? FMath::RadiansToDegrees(FMath::Atan2(Input.Stick.Y, Input.Stick.X)) : State.Yaw;
		const double Off = FMath::FindDeltaAngleDegrees(State.Yaw, Wanted);
		if (bPushing)
		{
			StepTurn(State, Stats, Off, Dt);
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
		const double Facing = FMath::Cos(FMath::DegreesToRadians(FMath::FindDeltaAngleDegrees(State.Yaw, Wanted)));
		const double Aligned = FMath::Clamp((Facing + 0.35) / 1.35, 0.0, 1.0);
		const double Top = Input.bSprint ? Stats.GearSpeeds[State.Gear] : Stats.WalkSpeed;
		const double Target = bPushing ? Top * Push * Aligned : 0.0;

		const double Accel = Stats.Acceleration();
		const double Brake = Stats.Braking();
		Ahead = Approach(Ahead, Target, (Ahead < 0.0 || Ahead > Target ? Brake : Accel) * Dt);
		Side = Approach(Side * FMath::Exp(-Stats.Grip * Dt), 0.0, Brake * 0.25 * Dt);
		State.Velocity = Forward * Ahead + Right * Side;

		StepGears(State, Stats, Input, Push, bPushing ? Off : 0.0, Dt);
	}
}
