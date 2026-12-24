#include "Rules/MonsterRoster.h"

namespace KaijuRoster
{
	FMonsterMoveStats GolemMove()
	{
		FMonsterMoveStats Stats;
		Stats.GearSpeeds = { 25.f };
		Stats.WalkSpeed = 13.f;
		Stats.TimeToTop = 2.5f;
		Stats.TimeToStop = 1.5f;
		Stats.TurnRateAtTop = 60.f;
		Stats.TurnRateStanding = 90.f;
		Stats.TurnEase = 0.22f;
		Stats.Grip = 5.f;
		return Stats;
	}

	FMonsterMoveStats FenrirMove()
	{
		FMonsterMoveStats Stats;
		Stats.GearSpeeds = { 22.f, 35.f, 50.f, 62.f };
		Stats.WalkSpeed = 16.f;
		Stats.TimeToTop = 1.5f;
		Stats.TimeToStop = 0.8f;
		Stats.TurnRateAtTop = 120.f;
		Stats.TurnRateStanding = 260.f;
		Stats.TurnEase = 0.08f;
		Stats.Grip = 6.f;
		Stats.GearFillTimes = { 0.35f, 0.6f, 0.9f };
		return Stats;
	}

	FMonsterFightStats GolemFight()
	{
		// Stone jabs: two slow punches, the second pushes.
		FMonsterStrike Jab;
		Jab.WindUp = 0.35f;
		Jab.Active = 0.12f;
		Jab.Recovery = 0.3f;
		Jab.Damage = { 45.f };
		Jab.Reach = 29.f;
		Jab.HalfArc = 45.f;
		Jab.FlinchTime = 0.25f;
		Jab.Steering = 0.3f;
		Jab.WindUpPose = FRotator(6, 25, 0);
		Jab.StrikePose = FRotator(-14, -25, 0);
		FMonsterStrike Push = Jab;
		Push.Recovery = 0.45f;
		Push.Speed = 10.f;
		Push.bShoves = true;
		Push.WindUpPose = FRotator(6, -25, 0);
		Push.StrikePose = FRotator(-18, 25, 0);

		// Wrecking arm: a wide swing that launches.
		FMonsterStrike Swing;
		Swing.WindUp = 0.9f;
		Swing.Active = 0.2f;
		Swing.Recovery = 0.7f;
		Swing.Damage = { 140.f };
		Swing.Reach = 34.f;
		Swing.HalfArc = 80.f;
		Swing.Speed = 35.f;
		Swing.LaunchFromGear = 0;
		Swing.LaunchAngle = 22.f;
		Swing.WaveRadius = 100.f;
		Swing.WaveLift = 9.f;
		Swing.WindUpPose = FRotator(12, 65, 0);
		Swing.StrikePose = FRotator(-20, -75, 0);

		FMonsterFightStats Stats;
		Stats.Light = { Jab, Push };
		Stats.Heavy = { Swing };
		Stats.TouchdownKeep = 0.5f;
		Stats.SlideBrake = 20.f;
		Stats.ShoveBrake = 30.f;
		Stats.StandUpSpeed = 2.f;
		Stats.GetUpTime = 1.2f;
		return Stats;
	}

	FMonsterFightStats FenrirFight()
	{
		// Snapping bites: three quick ones, even on the run.
		FMonsterStrike Bite;
		Bite.WindUp = 0.15f;
		Bite.Active = 0.08f;
		Bite.Recovery = 0.17f;
		Bite.Damage = { 25.f };
		Bite.Reach = 31.f;
		Bite.HalfArc = 42.f;
		Bite.FlinchTime = 0.2f;
		Bite.Steering = 1.f;
		Bite.WindUpPose = FRotator(8, 0, 0);
		Bite.StrikePose = FRotator(-10, 0, 0);
		FMonsterStrike LastBite = Bite;
		LastBite.Recovery = 0.3f;

		// Shoulder check: a full-body ram, as hard as she is fast.
		FMonsterStrike Ram;
		Ram.WindUp = 0.4f;
		Ram.Active = 0.25f;
		Ram.Recovery = 0.45f;
		Ram.Damage = { 60.f, 60.f, 85.f, 110.f };
		Ram.Reach = 29.f;
		Ram.HalfArc = 55.f;
		Ram.RunningShare = 1.f;
		Ram.LungeSpeed = 20.f;
		Ram.LaunchFromGear = 2;
		Ram.bShoves = true;
		Ram.LaunchAngle = 14.f;
		Ram.SpeedKept = 0.3f;
		Ram.Steering = 1.f;
		Ram.WaveRadius = 50.f;
		Ram.WaveLift = 6.f;
		Ram.WindUpPose = FRotator(-8, 0, -10);
		Ram.StrikePose = FRotator(6, 15, 18);

		FMonsterFightStats Stats;
		Stats.Light = { Bite, Bite, LastBite };
		Stats.Heavy = { Ram };
		Stats.TouchdownKeep = 0.6f;
		Stats.SlideBrake = 20.f;
		Stats.ShoveBrake = 20.f;
		// She lands on her feet.
		Stats.StandUpSpeed = 15.f;
		Stats.GetUpTime = 0.5f;
		return Stats;
	}
}
