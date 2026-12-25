#include "Rules/MonsterRoster.h"

namespace
{
	struct FBoneTurn
	{
		const TCHAR* Bone;
		FRotator Turn;
	};

	FMonsterPose Pose(const FVector& Shift, std::initializer_list<FBoneTurn> Bones)
	{
		FMonsterPose Out;
		Out.Shift = Shift;
		for (const FBoneTurn& Bone : Bones)
		{
			Out.Bones.Add(Bone.Bone, Bone.Turn);
		}
		return Out;
	}

	/** The same for both arms or both legs: given for the right side, the left one mirrors it. */
	FMonsterPose Both(const FVector& Shift, std::initializer_list<FBoneTurn> Middle, std::initializer_list<FBoneTurn> Sides)
	{
		FMonsterPose Out = Pose(Shift, Middle);
		for (const FBoneTurn& Bone : Sides)
		{
			Out.Bones.Add(*(FString(Bone.Bone) + TEXT("_r")), Bone.Turn);
			Out.Bones.Add(*(FString(Bone.Bone) + TEXT("_l")), FRotator(Bone.Turn.Pitch, -Bone.Turn.Yaw, -Bone.Turn.Roll));
		}
		return Out;
	}

	FGaitPace Pace(float Speed, float Stride, float Grounded, float Lift, std::initializer_list<float> Order)
	{
		FGaitPace Out;
		Out.Speed = Speed;
		Out.Stride = Stride;
		Out.Grounded = Grounded;
		Out.Lift = Lift;
		Out.Order = Order;
		return Out;
	}

	/** Left and right. Given for the right side, where y is positive. */
	void AddPair(FMonsterRig& Rig, const FString& Name, const FString& Parent, const FVector& Joint, bool bSharedParent = false)
	{
		Rig.Add(*(Name + TEXT("_l")), *(bSharedParent ? Parent : Parent + TEXT("_l")), Joint * FVector(1, -1, 1));
		Rig.Add(*(Name + TEXT("_r")), *(bSharedParent ? Parent : Parent + TEXT("_r")), Joint);
	}
}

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

	static FMonsterSpecial Brace()
	{
		FMonsterSpecial Move;
		Move.Kind = EMoveKind::Brace;
		FMonsterStrike& Strike = Move.Strike;
		Strike.WindUp = 0.2f;
		Strike.Active = 0.f;
		Strike.Recovery = 0.25f;
		Strike.Hold = 1.f;
		Strike.Steering = 1.f;
		Strike.HoldPose = Both(FVector(2.5, 0, -8.5), { { TEXT("pelvis"), { -10, 0, 0 } }, { TEXT("spine"), { -16, 0, 0 } }, { TEXT("chest"), { -10, 0, 0 } }, { TEXT("head"), { 16, 0, 0 } } },
			{ { TEXT("upperarm"), { 92, -38, 0 } }, { TEXT("forearm"), { 78, 0, 0 } } });
		Strike.WindUpPose = Strike.HoldPose;
		return Move;
	}

	static FMonsterSpecial Hurl()
	{
		FMonsterSpecial Move;
		Move.Kind = EMoveKind::Hurl;
		Move.Cooldown = 0.6f;
		Move.Grip = 1.5f;
		Move.Turn = 260.f;
		FMonsterStrike& Strike = Move.Strike;
		Strike.WindUp = 0.5f;
		Strike.Active = 0.15f;
		Strike.Recovery = 0.6f;
		Strike.Hold = 0.85f;
		Strike.Damage = { 60.f };
		Strike.Reach = 32.f;
		Strike.HalfArc = 45.f;
		Strike.Speed = 40.f;
		Strike.LaunchFromGear = 0;
		Strike.LaunchAngle = 10.f;
		Strike.Steering = 0.4f;
		Strike.WindUpPose = Both(FVector(-3, 0, -4), { { TEXT("spine"), { 4, 0, 0 } }, { TEXT("chest"), { 10, 0, 0 } }, { TEXT("head"), { -8, 0, 0 } } },
			{ { TEXT("upperarm"), { 38, 40, -62 } }, { TEXT("forearm"), { 42, 0, 0 } } });
		Strike.StrikePose = Both(FVector(6, 0, -8), { { TEXT("pelvis"), { -10, 0, 0 } }, { TEXT("spine"), { -20, 0, 0 } }, { TEXT("chest"), { -14, 0, 0 } }, { TEXT("head"), { 28, 0, 0 } } },
			{ { TEXT("upperarm"), { 80, -16, 0 } }, { TEXT("forearm"), { 24, 0, 0 } } });
		Strike.HoldPose = Both(FVector(-1, 0, -1), { { TEXT("spine"), { 5, 0, 0 } }, { TEXT("chest"), { 8, 0, 0 } }, { TEXT("head"), { 12, 0, 0 } } },
			{ { TEXT("upperarm"), { 168, 0, -14 } }, { TEXT("forearm"), { 14, 0, 0 } } });
		Move.EndPose = Both(FVector(7, 0, -7), { { TEXT("pelvis"), { -12, 0, 0 } }, { TEXT("spine"), { -24, 0, 0 } }, { TEXT("chest"), { -20, 0, 0 } }, { TEXT("head"), { 30, 0, 0 } } },
			{ { TEXT("upperarm"), { 84, 0, -8 } }, { TEXT("forearm"), { 6, 0, 0 } } });
		return Move;
	}

	static FMonsterSpecial Avalanche()
	{
		FMonsterSpecial Move;
		Move.Kind = EMoveKind::Roll;
		Move.Cooldown = 1.5f;
		Move.Speed = { 40.f };
		Move.Push = 16.f;
		Move.Turn = 34.f;
		Move.OpenTime = 0.9f;
		FMonsterStrike& Strike = Move.Strike;
		Strike.WindUp = 0.8f;
		Strike.Active = 0.f;
		Strike.Recovery = 0.7f;
		Strike.Hold = 5.f;
		Strike.Damage = { 40.f, 120.f };
		Strike.FullSpeed = 40.f;
		Strike.Reach = 24.f;
		Strike.HalfArc = 70.f;
		Strike.RunningShare = 1.f;
		Strike.LaunchFromGear = 0;
		Strike.LaunchAngle = 24.f;
		Strike.SpeedKept = 0.7f;
		Strike.bArmoured = true;
		Strike.Steering = 1.f;
		Strike.WindUpPose = Both(FVector(1, 0, -9), { { TEXT("pelvis"), { -14, 0, 0 } }, { TEXT("spine"), { -34, 0, 0 } }, { TEXT("chest"), { -30, 0, 0 } }, { TEXT("head"), { -26, 0, 0 } } },
			{ { TEXT("upperarm"), { 52, -20, 0 } }, { TEXT("forearm"), { 64, 0, 0 } } });
		// As round as his joints allow, which was worked out by trying many.
		Strike.HoldPose = Both(FVector::ZeroVector, { { TEXT("spine"), { -60, 0, 0 } }, { TEXT("chest"), { -58, 0, 0 } }, { TEXT("head"), { -55, 0, 0 } } },
			{ { TEXT("upperarm"), { 48, -20, 14 } }, { TEXT("forearm"), { 102, 0, 0 } }, { TEXT("thigh"), { 101, 0, 0 } }, { TEXT("shin"), { -119, 0, 0 } }, { TEXT("foot"), { 20, 0, 0 } } });
		return Move;
	}

	static FMonsterSpecial Rebuild()
	{
		FMonsterSpecial Move;
		Move.Kind = EMoveKind::Rebuild;
		Move.Cooldown = 0.5f;
		Move.Within = 34.f;
		Move.Amount = 240.f;
		FMonsterStrike& Strike = Move.Strike;
		Strike.WindUp = 1.2f;
		Strike.Active = 0.f;
		Strike.Recovery = 0.6f;
		// Down to the rubble, and then up and wide with what he took.
		Strike.WindUpPose = Both(FVector(2, 0, -11), { { TEXT("pelvis"), { -12, 0, 0 } }, { TEXT("spine"), { -26, 0, 0 } }, { TEXT("chest"), { -22, 0, 0 } }, { TEXT("head"), { -6, 0, 0 } } },
			{ { TEXT("upperarm"), { 58, 24, -26 } }, { TEXT("forearm"), { 6, 0, 0 } } });
		Move.EndPose = Both(FVector(0, 0, -1), { { TEXT("spine"), { 8, 0, 0 } }, { TEXT("chest"), { 14, 0, 0 } }, { TEXT("head"), { 16, 0, 0 } } },
			{ { TEXT("upperarm"), { 24, 30, -58 } }, { TEXT("forearm"), { 74, 0, 0 } } });
		return Move;
	}

	static FMonsterSpecial Landslide()
	{
		FMonsterSpecial Move;
		Move.Kind = EMoveKind::Landslide;
		Move.Within = 120.f;
		Move.Push = 40.f;
		FMonsterStrike& Strike = Move.Strike;
		Strike.WindUp = 1.5f;
		Strike.Active = 0.15f;
		Strike.Recovery = 1.f;
		Strike.Damage = { 100.f };
		Strike.Reach = 60.f;
		Strike.HalfArc = 180.f;
		Strike.bAllAround = true;
		Strike.bArmoured = true;
		Strike.Speed = 35.f;
		Strike.LaunchFromGear = 0;
		Strike.LaunchAngle = 34.f;
		Strike.WaveRadius = 220.f;
		Strike.WaveLift = 16.f;
		Strike.WindUpPose = Both(FVector(-3, 0, 0), { { TEXT("pelvis"), { 4, 0, 0 } }, { TEXT("spine"), { 12, 0, 0 } }, { TEXT("chest"), { 14, 0, 0 } }, { TEXT("head"), { 10, 0, 0 } } },
			{ { TEXT("upperarm"), { 176, 0, -8 } }, { TEXT("forearm"), { 28, 0, 0 } } });
		Strike.StrikePose = Both(FVector(5, 0, -13), { { TEXT("pelvis"), { -22, 0, 0 } }, { TEXT("spine"), { -34, 0, 0 } }, { TEXT("chest"), { -24, 0, 0 } }, { TEXT("head"), { 34, 0, 0 } } },
			{ { TEXT("upperarm"), { 74, 0, -12 } }, { TEXT("forearm"), { 0, 0, 0 } } });
		return Move;
	}

	FMonsterFightStats GolemFight()
	{
		// Stone jabs: two slow punches, the second pushes.
		FMonsterStrike Jab;
		Jab.WindUp = 0.35f;
		Jab.Active = 0.12f;
		Jab.Recovery = 0.3f;
		Jab.Damage = { 45.f };
		Jab.Reach = 32.f;
		Jab.HalfArc = 45.f;
		Jab.FlinchTime = 0.25f;
		Jab.Steering = 0.3f;
		Jab.WindUpPose = Pose(FVector(-1.5, 0, -1), {
			{ TEXT("pelvis"), { 0, 12, 0 } }, { TEXT("spine"), { 3, 12, 0 } }, { TEXT("chest"), { 4, 18, 0 } }, { TEXT("head"), { 0, -35, 0 } },
			{ TEXT("upperarm_r"), { -45, 0, -18 } }, { TEXT("forearm_r"), { 105, 0, 0 } }, { TEXT("upperarm_l"), { 35, 0, 10 } }, { TEXT("forearm_l"), { 55, 0, 0 } } });
		Jab.StrikePose = Pose(FVector(3.5, 0, -2), {
			{ TEXT("pelvis"), { -4, -14, 0 } }, { TEXT("spine"), { -8, -14, 0 } }, { TEXT("chest"), { -8, -20, 0 } }, { TEXT("head"), { 14, 40, 0 } },
			{ TEXT("upperarm_r"), { 88, 6, 0 } }, { TEXT("forearm_r"), { 8, 0, 0 } }, { TEXT("upperarm_l"), { -30, 0, 16 } }, { TEXT("forearm_l"), { 70, 0, 0 } } });
		FMonsterStrike Push = Jab;
		Push.Recovery = 0.45f;
		Push.Speed = 10.f;
		Push.bShoves = true;
		Push.WindUpPose = KaijuRules::Mirror(Jab.WindUpPose);
		Push.StrikePose = KaijuRules::Mirror(Jab.StrikePose);
		// He puts his whole weight behind the second.
		Push.StrikePose.Shift = FVector(5, 0, -3);
		Push.StrikePose.Bones[TEXT("spine")].Pitch = -14;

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
		Swing.WindUpPose = Pose(FVector(-2.5, 1, -2), {
			{ TEXT("pelvis"), { 2, 20, 2 } }, { TEXT("spine"), { 4, 26, 4 } }, { TEXT("chest"), { 6, 30, 6 } }, { TEXT("head"), { 0, -60, -6 } },
			{ TEXT("upperarm_r"), { 0, 25, -82 } }, { TEXT("forearm_r"), { 30, 0, 0 } }, { TEXT("upperarm_l"), { 40, 0, 14 } }, { TEXT("forearm_l"), { 40, 0, 0 } } });
		Swing.StrikePose = Pose(FVector(4, -1.5, -3.5), {
			{ TEXT("pelvis"), { -7, -22, -3 } }, { TEXT("spine"), { -14, -30, -5 } }, { TEXT("chest"), { -14, -34, -5 } }, { TEXT("head"), { 24, 62, 6 } },
			{ TEXT("upperarm_r"), { -8, -75, -44 } }, { TEXT("forearm_r"), { 22, 0, 0 } }, { TEXT("upperarm_l"), { -42, 0, 26 } }, { TEXT("forearm_l"), { 34, 0, 0 } } });

		// Held back, the arm goes on until he is wound up like a spring.
		Swing.Hold = 1.2f;
		Swing.ChargeBonus = 0.6f;
		Swing.HoldPose = Pose(FVector(-5, 2, -6), {
			{ TEXT("pelvis"), { 4, 30, 4 } }, { TEXT("spine"), { 7, 36, 8 } }, { TEXT("chest"), { 8, 42, 10 } }, { TEXT("head"), { -4, -78, -8 } },
			{ TEXT("upperarm_r"), { -10, 50, -104 } }, { TEXT("forearm_r"), { 60, 0, 0 } }, { TEXT("upperarm_l"), { 72, 0, 8 } }, { TEXT("forearm_l"), { 55, 0, 0 } } });

		FMonsterFightStats Stats;
		Stats.Light = { Jab, Push };
		Stats.Heavy = { Swing };
		Stats.Guard = Brace();
		Stats.Grab = Hurl();
		Stats.Travel = Avalanche();
		Stats.Signature = Rebuild();
		Stats.Ultimate = Landslide();
		// Slow to turn, so whoever gets behind him knocks him over.
		Stats.WeakBack = 18.f;
		Stats.TouchdownKeep = 0.5f;
		Stats.SlideBrake = 20.f;
		Stats.ShoveBrake = 30.f;
		Stats.StandUpSpeed = 2.f;
		Stats.GetUpTime = 1.2f;
		return Stats;
	}

	/** Fenrir at full length in the air, and coming down with her front paws reaching for the ground */
	static FMonsterPose Stretch()
	{
		return Both(FVector::ZeroVector, { { TEXT("pelvis"), { 6, 0, 0 } }, { TEXT("spine"), { 8, 0, 0 } }, { TEXT("chest"), { 4, 0, 0 } }, { TEXT("neck"), { -20, 0, 0 } }, { TEXT("head"), { 18, 0, 0 } }, { TEXT("jaw"), { -16, 0, 0 } }, { TEXT("tail_1"), { -34, 0, 0 } } },
			{ { TEXT("upperarm"), { 62, 0, -5 } }, { TEXT("forearm"), { 24, 0, 0 } }, { TEXT("paw"), { -24, 0, 0 } }, { TEXT("thigh"), { -46, 0, -5 } }, { TEXT("shin"), { 10, 0, 0 } }, { TEXT("hock"), { -40, 0, 0 } }, { TEXT("toes"), { -50, 0, 0 } } });
	}

	static FMonsterPose Reach()
	{
		return Both(FVector::ZeroVector, { { TEXT("pelvis"), { -4, 0, 0 } }, { TEXT("spine"), { -14, 0, 0 } }, { TEXT("chest"), { 2, 0, 0 } }, { TEXT("neck"), { 4, 0, 0 } }, { TEXT("head"), { 8, 0, 0 } }, { TEXT("jaw"), { -16, 0, 0 } }, { TEXT("tail_1"), { 10, 0, 0 } } },
			{ { TEXT("upperarm"), { 34, 0, -4 } }, { TEXT("forearm"), { 14, 0, 0 } }, { TEXT("paw"), { 6, 0, 0 } }, { TEXT("thigh"), { 24, 0, -4 } }, { TEXT("shin"), { -16, 0, 0 } }, { TEXT("hock"), { 10, 0, 0 } } });
	}

	static FMonsterSpecial Sidestep()
	{
		FMonsterSpecial Move;
		Move.Kind = EMoveKind::Sidestep;
		Move.Cooldown = 0.9f;
		Move.Distance = { 18.f };
		Move.Push = 4.5f;
		Move.Lasts = 0.25f;
		FMonsterStrike& Strike = Move.Strike;
		Strike.WindUp = 0.1f;
		Strike.Active = 0.f;
		Strike.Recovery = 0.1f;
		Strike.Hold = 1.5f;
		Strike.Steering = 1.f;
		Strike.WindUpPose = Both(FVector(0, 0, -5), { { TEXT("neck"), { -12, 0, 0 } }, { TEXT("head"), { 12, 0, 0 } } }, {});
		Strike.HoldPose = Both(FVector::ZeroVector, { { TEXT("pelvis"), { -6, 0, 0 } }, { TEXT("spine"), { -14, 0, 0 } }, { TEXT("chest"), { 10, 0, 0 } }, { TEXT("neck"), { 8, 0, 0 } }, { TEXT("jaw"), { -14, 0, 0 } }, { TEXT("tail_1"), { 26, 0, 0 } } },
			{ { TEXT("upperarm"), { 30, 0, -10 } }, { TEXT("forearm"), { -52, 0, 0 } }, { TEXT("paw"), { -30, 0, 0 } }, { TEXT("thigh"), { 30, 0, -8 } }, { TEXT("shin"), { -26, 0, 0 } }, { TEXT("hock"), { 24, 0, 0 } } });
		return Move;
	}

	static FMonsterSpecial Drag()
	{
		FMonsterSpecial Move;
		Move.Kind = EMoveKind::Drag;
		Move.Cooldown = 0.8f;
		Move.Grip = 2.f;
		Move.Drag = 0.33f;
		FMonsterStrike& Strike = Move.Strike;
		Strike.WindUp = 0.3f;
		Strike.Active = 0.12f;
		Strike.Recovery = 0.35f;
		Strike.Hold = 1.6f;
		Strike.Damage = { 50.f };
		Strike.Reach = 38.f;
		Strike.HalfArc = 42.f;
		Strike.Speed = 20.f;
		Strike.RunningShare = 1.2f;
		Strike.LaunchFromGear = 0;
		Strike.LaunchAngle = 12.f;
		Strike.Steering = 1.f;
		// Low and wide open, up into the bite, and then her head stays turned to what she drags.
		Strike.WindUpPose = Pose(FVector(-3, 0, -3), {
			{ TEXT("chest"), { -4, -6, 0 } }, { TEXT("neck"), { -20, -18, 0 } }, { TEXT("head"), { 14, 8, -16 } }, { TEXT("jaw"), { -40, 0, 0 } } });
		Strike.StrikePose = Pose(FVector(5, 0, -2), {
			{ TEXT("chest"), { -4, 6, 0 } }, { TEXT("neck"), { -26, 16, 0 } }, { TEXT("head"), { 22, 8, 26 } }, { TEXT("jaw"), { -22, 0, 0 } } });
		Strike.HoldPose = Pose(FVector(1, 0, -3), {
			{ TEXT("pelvis"), { 0, -5, 0 } }, { TEXT("chest"), { -5, 9, 5 } }, { TEXT("neck"), { -40, 34, 0 } }, { TEXT("head"), { 10, 22, 30 } }, { TEXT("jaw"), { -16, 0, 0 } }, { TEXT("tail_1"), { -14, -12, 0 } } });
		return Move;
	}

	static FMonsterSpecial WallKick()
	{
		FMonsterSpecial Move;
		Move.Kind = EMoveKind::WallKick;
		Move.Cooldown = 0.4f;
		Move.Within = 25.f;
		Move.Amount = 40.f;
		Move.Speed = { 35.f };
		Move.Push = 11.f;
		FMonsterStrike& Strike = Move.Strike;
		Strike.WindUp = 0.2f;
		Strike.Active = 0.f;
		Strike.Recovery = 0.12f;
		Strike.Hold = 3.f;
		Strike.Steering = 1.f;
		// All four feet gathered against the wall
		Strike.WindUpPose = Both(FVector(0, 0, -2), { { TEXT("pelvis"), { -10, 0, 0 } }, { TEXT("spine"), { -16, 0, 0 } }, { TEXT("chest"), { -6, 0, 0 } }, { TEXT("neck"), { 14, 0, 0 } }, { TEXT("tail_1"), { -20, 0, 0 } } },
			{ { TEXT("upperarm"), { 52, 0, -6 } }, { TEXT("forearm"), { -34, 0, 0 } }, { TEXT("thigh"), { 44, 0, -6 } }, { TEXT("shin"), { -30, 0, 0 } }, { TEXT("hock"), { 30, 0, 0 } } });
		Strike.HoldPose = Stretch();
		Move.EndPose = Reach();
		return Move;
	}

	static FMonsterSpecial Pounce()
	{
		FMonsterSpecial Move;
		Move.Kind = EMoveKind::Pounce;
		Move.Cooldown = 1.f;
		Move.Distance = { 45.f, 65.f, 88.f, 110.f };
		Move.Speed = { 42.f, 52.f, 63.f, 74.f };
		Move.AimHelp = 25.f;
		Move.OpenTime = 1.f;
		FMonsterStrike& Strike = Move.Strike;
		Strike.WindUp = 0.3f;
		Strike.Active = 0.f;
		Strike.Recovery = 0.4f;
		Strike.Hold = 3.f;
		Strike.Damage = { 60.f, 90.f, 125.f, 160.f };
		Strike.Reach = 36.f;
		Strike.HalfArc = 40.f;
		Strike.RunningShare = 0.55f;
		Strike.StaggerTime = 0.9f;
		Strike.LaunchAngle = 16.f;
		Strike.bTripsFromBehind = true;
		Strike.bArmoured = true;
		Strike.SpeedKept = 0.15f;
		Strike.Steering = 1.f;
		Strike.WindUpPose = Both(FVector(-5, 0, -7), { { TEXT("pelvis"), { 10, 0, 0 } }, { TEXT("chest"), { -10, 0, 0 } }, { TEXT("neck"), { -18, 0, 0 } }, { TEXT("head"), { 16, 0, 0 } }, { TEXT("jaw"), { -10, 0, 0 } }, { TEXT("tail_1"), { 20, 0, 0 } } }, {});
		Strike.HoldPose = Stretch();
		Strike.HoldPose.Bones[TEXT("jaw")] = FRotator(-38, 0, 0);
		Strike.HoldPose.Bones[TEXT("upperarm_l")].Pitch = Strike.HoldPose.Bones[TEXT("upperarm_r")].Pitch = 72;
		Move.EndPose = Reach();
		Move.EndPose.Bones[TEXT("jaw")] = FRotator(-38, 0, 0);
		return Move;
	}

	static FMonsterSpecial Unchained()
	{
		FMonsterSpecial Move;
		Move.Kind = EMoveKind::Unchained;
		Move.Lasts = 6.f;
		FMonsterStrike& Strike = Move.Strike;
		Strike.WindUp = 0.8f;
		Strike.Active = 0.f;
		Strike.Recovery = 0.15f;
		Strike.bArmoured = true;
		// A howl, straight up
		Strike.WindUpPose = Pose(FVector(-3, 0, -3), {
			{ TEXT("pelvis"), { 10, 0, 0 } }, { TEXT("spine"), { 6, 0, 0 } }, { TEXT("chest"), { 8, 0, 0 } }, { TEXT("neck"), { 34, 0, 0 } }, { TEXT("head"), { 26, 0, 0 } }, { TEXT("jaw"), { -34, 0, 0 } }, { TEXT("tail_1"), { -24, 0, 0 } } });
		return Move;
	}

	FMonsterFightStats FenrirFight()
	{
		// Snapping bites: three quick ones, even on the run.
		FMonsterStrike Bite;
		Bite.WindUp = 0.15f;
		Bite.Active = 0.08f;
		Bite.Recovery = 0.17f;
		Bite.Damage = { 25.f };
		Bite.Reach = 38.f;
		Bite.HalfArc = 42.f;
		Bite.FlinchTime = 0.2f;
		Bite.Steering = 1.f;
		Bite.WindUpPose = Pose(FVector(-2, 0, -1.2), {
			{ TEXT("chest"), { 4, 0, 0 } }, { TEXT("neck"), { 24, 0, 0 } }, { TEXT("head"), { -8, 0, 0 } }, { TEXT("jaw"), { -34, 0, 0 } } });
		Bite.StrikePose = Pose(FVector(3, 0, -1), {
			{ TEXT("chest"), { -6, 0, 0 } }, { TEXT("neck"), { -34, 0, 0 } }, { TEXT("head"), { 28, 0, 0 } }, { TEXT("jaw"), { 0, 0, 0 } } });
		FMonsterStrike LastBite = Bite;
		LastBite.Recovery = 0.3f;
		// The last one tears sideways.
		LastBite.WindUpPose.Bones[TEXT("neck")] = FRotator(20, 26, 0);
		LastBite.WindUpPose.Bones[TEXT("head")] = FRotator(-6, 16, 22);
		LastBite.StrikePose.Bones[TEXT("neck")] = FRotator(-30, -24, 0);
		LastBite.StrikePose.Bones[TEXT("head")] = FRotator(24, -22, -28);

		// Shoulder check: a full-body ram, as hard as she is fast.
		FMonsterStrike Ram;
		Ram.WindUp = 0.4f;
		Ram.Active = 0.25f;
		Ram.Recovery = 0.45f;
		Ram.Damage = { 60.f, 60.f, 85.f, 110.f };
		Ram.Reach = 37.f;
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
		Ram.WindUpPose = Pose(FVector(-3, 0, -3), {
			{ TEXT("pelvis"), { -3, 0, 0 } }, { TEXT("chest"), { -4, -8, -6 } }, { TEXT("neck"), { -14, -16, 0 } }, { TEXT("head"), { 8, 8, 0 } } });
		Ram.StrikePose = Pose(FVector(4, 0, -1), {
			{ TEXT("pelvis"), { 4, 6, 8 } }, { TEXT("chest"), { 3, 12, 14 } }, { TEXT("neck"), { -30, 26, 0 } }, { TEXT("head"), { 6, 14, 0 } }, { TEXT("tail_1"), { -20, 0, 0 } } });

		LastBite.bTripsFromBehind = Ram.bTripsFromBehind = true;

		FMonsterFightStats Stats;
		Stats.Light = { Bite, Bite, LastBite };
		Stats.Heavy = { Ram };
		Stats.Guard = Sidestep();
		Stats.Grab = Drag();
		Stats.Travel = WallKick();
		Stats.Signature = Pounce();
		Stats.Ultimate = Unchained();
		Stats.TouchdownKeep = 0.6f;
		Stats.SlideBrake = 20.f;
		Stats.ShoveBrake = 20.f;
		// She lands on her feet.
		Stats.StandUpSpeed = 15.f;
		Stats.GetUpTime = 0.5f;
		return Stats;
	}

	FMonsterBodyStats GolemBody()
	{
		FMonsterBodyStats Stats;
		Stats.Gait.Paces = { Pace(0, 14, 0.66f, 2.2f, { 0, 0.5f }), Pace(13, 21, 0.62f, 3.f, { 0, 0.5f }), Pace(25, 30, 0.53f, 4.5f, { 0, 0.5f }) };
		Stats.Gait.SlowestRhythm = 0.6f;
		Stats.Gait.TurnPerStride = 105.f;
		Stats.Gait.Untidy = 1.5f;
		Stats.Gait.MostReach = 9.5f;

		FMonsterLeg Leg;
		Leg.Toe = 4.f;
		Leg.Bones = { TEXT("thigh_l"), TEXT("shin_l"), TEXT("foot_l") };
		Stats.Legs.Add(Leg);
		Leg.Bones = { TEXT("thigh_r"), TEXT("shin_r"), TEXT("foot_r") };
		Stats.Legs.Add(Leg);

		Stats.Crouch = FVector2D(0.6, 1.8);
		Stats.FastSpeed = 25.f;
		Stats.HeelRise = 38.f;
		Stats.Droop = 12.f;
		Stats.Twist = 7.f;
		Stats.ArmSwing = 30.f;
		Stats.Sway = 1.6f;
		Stats.SwayRoll = 4.f;
		Stats.RunLean = 13.f;
		Stats.Lean = 1.1f;
		Stats.LeanMost = 14.f;
		Stats.Rhythm = 0.9f;
		Stats.StepSink = 1.1f;
		Stats.BreathTime = 6.f;
		Stats.Breath = 1.6f;

		Stats.FlinchPose = Pose(FVector(-2, 0, -1), {
			{ TEXT("spine"), { 7, 0, 0 } }, { TEXT("chest"), { 9, 8, 4 } }, { TEXT("head"), { 14, 10, 0 } },
			{ TEXT("upperarm_l"), { -14, 0, 12 } }, { TEXT("upperarm_r"), { -14, 0, -12 } } });
		Stats.ShovedPose = Pose(FVector(-3, 0, -3), {
			{ TEXT("pelvis"), { -8, 0, 0 } }, { TEXT("spine"), { -8, 0, 0 } }, { TEXT("chest"), { -6, 0, 0 } }, { TEXT("head"), { 12, 0, 0 } },
			{ TEXT("upperarm_l"), { 48, 0, 22 } }, { TEXT("forearm_l"), { 45, 0, 0 } }, { TEXT("upperarm_r"), { 48, 0, -22 } }, { TEXT("forearm_r"), { 45, 0, 0 } } });
		Stats.FlyingPose = Pose(FVector::ZeroVector, {
			{ TEXT("spine"), { -10, 0, 0 } }, { TEXT("chest"), { -10, 0, 0 } }, { TEXT("head"), { -16, 0, 0 } },
			{ TEXT("upperarm_l"), { 70, 0, 40 } }, { TEXT("forearm_l"), { 25, 0, 0 } }, { TEXT("upperarm_r"), { 82, 0, -34 } }, { TEXT("forearm_r"), { 30, 0, 0 } },
			{ TEXT("thigh_l"), { 42, 0, 6 } }, { TEXT("shin_l"), { -50, 0, 0 } }, { TEXT("thigh_r"), { 24, 0, -8 } }, { TEXT("shin_r"), { -34, 0, 0 } } });
		// Mostly he goes over backwards, so his arms, head and heels sink back to the street behind his thick chest. His arms are near him, because a street is no wider than he is.
		Stats.DownPose = Pose(FVector::ZeroVector, {
			{ TEXT("spine"), { 4, 0, 3 } }, { TEXT("chest"), { 0, 0, 4 } }, { TEXT("head"), { 36, 28, 8 } },
			{ TEXT("upperarm_l"), { -7, 0, 24 } }, { TEXT("forearm_l"), { -14, 0, -42 } }, { TEXT("upperarm_r"), { -6, 0, -6 } }, { TEXT("forearm_r"), { -12, 0, -5 } },
			{ TEXT("thigh_l"), { -7, 0, 16 } }, { TEXT("shin_l"), { -2, 0, -6 } }, { TEXT("thigh_r"), { -4, 0, -10 } }, { TEXT("shin_r"), { -10, 0, 0 } } });
		// On his face they sink forward instead, one knee is drawn up, and his head lies on its side.
		Stats.FacePose = Pose(FVector::ZeroVector, {
			{ TEXT("spine"), { -3, 0, -3 } }, { TEXT("chest"), { -2, 0, -4 } }, { TEXT("head"), { 4, 34, 6 } },
			{ TEXT("upperarm_l"), { 16, 0, 24 } }, { TEXT("forearm_l"), { 12, 0, -42 } }, { TEXT("upperarm_r"), { 14, 0, -6 } }, { TEXT("forearm_r"), { 10, 0, -5 } },
			{ TEXT("thigh_l"), { 8, 0, 16 } }, { TEXT("shin_l"), { -6, 0, -6 } }, { TEXT("thigh_r"), { 9, 0, -10 } }, { TEXT("shin_r"), { -4, 0, 0 } } });
		Stats.StaggerPose = Pose(FVector(-4, 0, -4), {
			{ TEXT("pelvis"), { 4, 0, 4 } }, { TEXT("spine"), { 12, 6, 6 } }, { TEXT("chest"), { 10, 8, 4 } }, { TEXT("head"), { 16, 14, 10 } },
			{ TEXT("upperarm_l"), { 40, 0, 62 } }, { TEXT("forearm_l"), { 40, 0, 0 } }, { TEXT("upperarm_r"), { -24, 0, -48 } }, { TEXT("forearm_r"), { 34, 0, 0 } } });
		Stats.LiftedPose = Stats.FlyingPose;
		// On his back or on his face, one arm still reaching up for something to hold on to
		Stats.DraggedPose = Pose(FVector::ZeroVector, {
			{ TEXT("spine"), { 0, 5, 6 } }, { TEXT("chest"), { 0, 8, 6 } }, { TEXT("head"), { 0, 16, 8 } },
			{ TEXT("upperarm_l"), { 96, 0, 34 } }, { TEXT("forearm_l"), { 40, 0, 0 } }, { TEXT("upperarm_r"), { -6, 0, -58 } }, { TEXT("forearm_r"), { 20, 0, 0 } },
			{ TEXT("thigh_l"), { 26, 0, 10 } }, { TEXT("shin_l"), { -44, 0, 0 } }, { TEXT("thigh_r"), { 4, 0, -12 } }, { TEXT("shin_r"), { -10, 0, 0 } } });
		Stats.AngryPose = Both(FVector(0.5, 0, -1.5), { { TEXT("spine"), { -7, 0, 0 } }, { TEXT("chest"), { -8, 0, 0 } }, { TEXT("head"), { 12, 0, 0 } } },
			{ { TEXT("upperarm"), { 8, 0, -15 } }, { TEXT("forearm"), { 26, 0, 0 } } });
		Stats.BallMiddle = FVector(6.5, 0.0, 22.0);
		Stats.BallRadius = 13.f;
		Stats.LiftTilt = 80.f;
		Stats.DragTilt = 86.f;
		Stats.FlyingTilt = 72.f;
		Stats.DownTilt = 88.f;
		Stats.Thickness = 7.f;
		Stats.SwingPeak = FVector2D(0.5, 0.5);
		return Stats;
	}

	FMonsterBodyStats FenrirBody()
	{
		FMonsterBodyStats Stats;
		// Front left, front right, hind left, hind right: a walk, a trot, a canter and a gallop.
		Stats.Gait.Paces = {
			Pace(0, 13, 0.62f, 1.6f, { 0.25f, 0.75f, 0, 0.5f }), Pace(16, 24, 0.58f, 2.6f, { 0.25f, 0.75f, 0, 0.5f }),
			Pace(22, 29, 0.46f, 3.4f, { 0, 0.5f, 0.5f, 0 }), Pace(35, 42, 0.35f, 4.5f, { 0.3f, 0.6f, 0, 0.3f }),
			Pace(50, 60, 0.27f, 5.5f, { 0.5f, 0.62f, 0, 0.12f }), Pace(62, 76, 0.22f, 6.f, { 0.5f, 0.62f, 0, 0.12f }) };
		Stats.Gait.SlowestRhythm = 1.f;
		Stats.Gait.TurnPerStride = 100.f;
		Stats.Gait.Untidy = 1.2f;
		Stats.Gait.MostReach = 9.5f;
		Stats.Gait.MostUp = 4;

		const auto Leg = [](std::initializer_list<const TCHAR*> Bones, const TCHAR* Side, bool bFront)
		{
			FMonsterLeg Out;
			for (const TCHAR* Bone : Bones)
			{
				Out.Bones.Add(*(FString(Bone) + Side));
			}
			Out.bFront = bFront;
			Out.Toe = 2.2f;
			Out.Glide = bFront ? 0.28f : 0.f;
			return Out;
		};
		for (const TCHAR* Side : { TEXT("_l"), TEXT("_r") })
		{
			Stats.Legs.Add(Leg({ TEXT("upperarm"), TEXT("forearm"), TEXT("paw") }, Side, true));
		}
		for (const TCHAR* Side : { TEXT("_l"), TEXT("_r") })
		{
			Stats.Legs.Add(Leg({ TEXT("thigh"), TEXT("shin"), TEXT("hock"), TEXT("toes") }, Side, false));
		}

		Stats.Crouch = FVector2D(0.2, 2.6);
		Stats.FastSpeed = 62.f;
		Stats.HeelRise = 48.f;
		Stats.Droop = 40.f;
		Stats.Twist = 3.f;
		Stats.ArmSwing = 0.f;
		Stats.Sway = 0.4f;
		Stats.SwayRoll = 1.5f;
		Stats.Flex = 11.f;
		Stats.RunLean = 2.f;
		Stats.Lean = 0.22f;
		Stats.LeanMost = 16.f;
		Stats.Rhythm = 2.f;
		Stats.StepSink = 0.35f;
		Stats.BreathTime = 3.4f;
		Stats.Breath = 1.8f;

		Stats.FlinchPose = Pose(FVector(-1.5, 0, -1), {
			{ TEXT("chest"), { 4, 8, 6 } }, { TEXT("neck"), { 10, 24, 0 } }, { TEXT("head"), { -14, 16, 12 } }, { TEXT("jaw"), { -16, 0, 0 } } });
		Stats.ShovedPose = Pose(FVector(-2, 0, -4), {
			{ TEXT("chest"), { -5, 0, 0 } }, { TEXT("neck"), { -12, 0, 0 } }, { TEXT("head"), { 10, 0, 0 } }, { TEXT("jaw"), { -20, 0, 0 } } });
		Stats.FlyingPose = Pose(FVector::ZeroVector, {
			{ TEXT("spine"), { -12, 12, 0 } }, { TEXT("chest"), { -8, 14, 0 } }, { TEXT("neck"), { 14, 20, 0 } }, { TEXT("head"), { -14, 10, 0 } }, { TEXT("jaw"), { -26, 0, 0 } },
			{ TEXT("upperarm_l"), { 38, 0, 6 } }, { TEXT("forearm_l"), { 30, 0, 0 } }, { TEXT("paw_l"), { -50, 0, 0 } },
			{ TEXT("upperarm_r"), { 10, 0, -10 } }, { TEXT("forearm_r"), { 44, 0, 0 } }, { TEXT("paw_r"), { -60, 0, 0 } },
			{ TEXT("thigh_l"), { 20, 0, 8 } }, { TEXT("shin_l"), { -28, 0, 0 } }, { TEXT("hock_l"), { 20, 0, 0 } },
			{ TEXT("thigh_r"), { -22, 0, -8 } }, { TEXT("shin_r"), { -10, 0, 0 } }, { TEXT("hock_r"), { -24, 0, 0 } }, { TEXT("tail_1"), { -30, 14, 0 } } });
		Stats.DownPose = Pose(FVector(-3, 0, -7), {
			{ TEXT("pelvis"), { 5, 0, 0 } }, { TEXT("chest"), { -7, 0, 0 } }, { TEXT("neck"), { -8, 0, 0 } }, { TEXT("head"), { 12, 0, 0 } }, { TEXT("jaw"), { -18, 0, 0 } }, { TEXT("tail_1"), { -34, 0, 0 } } });
		Stats.StaggerPose = Pose(FVector(-3, 0, -6), {
			{ TEXT("pelvis"), { 7, 0, -4 } }, { TEXT("chest"), { -9, -4, -6 } }, { TEXT("neck"), { -24, -16, 0 } }, { TEXT("head"), { 4, -12, -20 } }, { TEXT("jaw"), { -26, 0, 0 } }, { TEXT("tail_1"), { -30, 16, 0 } } });
		Stats.LiftedPose = Pose(FVector::ZeroVector, {
			{ TEXT("spine"), { 12, 8, 0 } }, { TEXT("chest"), { 12, 6, 0 } }, { TEXT("neck"), { 20, -24, 0 } }, { TEXT("head"), { 14, -16, 0 } }, { TEXT("jaw"), { -36, 0, 0 } },
			{ TEXT("upperarm_l"), { 40, 0, 10 } }, { TEXT("forearm_l"), { -30, 0, 0 } }, { TEXT("paw_l"), { -40, 0, 0 } },
			{ TEXT("upperarm_r"), { 6, 0, -12 } }, { TEXT("forearm_r"), { -56, 0, 0 } }, { TEXT("paw_r"), { -40, 0, 0 } },
			{ TEXT("thigh_l"), { 32, 0, 12 } }, { TEXT("shin_l"), { -34, 0, 0 } }, { TEXT("hock_l"), { 26, 0, 0 } },
			{ TEXT("thigh_r"), { -14, 0, -12 } }, { TEXT("shin_r"), { -6, 0, 0 } }, { TEXT("hock_r"), { -20, 0, 0 } }, { TEXT("tail_1"), { -30, 20, 0 } } });
		Stats.DraggedPose = Stats.LiftedPose;
		Stats.AngryPose = Pose(FVector(0, 0, -1.4), {
			{ TEXT("chest"), { -4, 0, 0 } }, { TEXT("neck"), { -14, 0, 0 } }, { TEXT("head"), { 10, 0, 0 } }, { TEXT("jaw"), { -20, 0, 0 } }, { TEXT("tail_1"), { -22, 0, 0 } } });
		Stats.LiftTilt = 120.f;
		Stats.DragTilt = 80.f;
		Stats.FlyingTilt = 58.f;
		// She lands on her feet.
		Stats.DownTilt = 0.f;
		// But out of health she lies on her right side: head, tail and all four paws sink to the street.
		Stats.FallenTilt = 86.f;
		Stats.FallenPose = Pose(FVector(0, 2.6, 0), {
			{ TEXT("spine"), { -4, 0, 0 } }, { TEXT("chest"), { -4, 3, 0 } }, { TEXT("neck"), { -18, 4, 0 } }, { TEXT("head"), { -6, 7, 0 } }, { TEXT("jaw"), { -14, 0, 0 } },
			{ TEXT("upperarm_l"), { 20, 0, -7 } }, { TEXT("forearm_l"), { -24, 0, -8 } }, { TEXT("paw_l"), { -34, 0, -3 } },
			{ TEXT("upperarm_r"), { 0, 0, 3 } }, { TEXT("forearm_r"), { -34, 0, -1 } }, { TEXT("paw_r"), { -40, 0, 0 } },
			{ TEXT("thigh_l"), { -4, 0, -16 } }, { TEXT("shin_l"), { -16, 0, 0 } }, { TEXT("hock_l"), { 12, 0, 0 } },
			{ TEXT("thigh_r"), { 14, 0, 4 } }, { TEXT("shin_r"), { -22, 0, -2 } }, { TEXT("hock_r"), { 16, 0, 4 } },
			{ TEXT("tail_1"), { -16, -10, 0 } }, { TEXT("tail_2"), { -6, -7, 0 } }, { TEXT("tail_3"), { 0, -4, 0 } } });
		Stats.Thickness = 7.f;
		// Her light blow sounds of teeth meeting.
		Stats.SwingPeak = FVector2D(0.05, 0.18);
		return Stats;
	}

	FMonsterRig GolemRig()
	{
		FMonsterRig Rig;
		Rig.Add(TEXT("root"), NAME_None, FVector::ZeroVector);
		Rig.Add(TEXT("pelvis"), TEXT("root"), FVector(0, 0, 19));
		Rig.Add(TEXT("spine"), TEXT("pelvis"), FVector(0, 0, 25));
		Rig.Add(TEXT("chest"), TEXT("spine"), FVector(0, 0, 32));
		Rig.Add(TEXT("head"), TEXT("chest"), FVector(3, 0, 42));
		AddPair(Rig, TEXT("thigh"), TEXT("pelvis"), FVector(0, 5.5, 18), true);
		AddPair(Rig, TEXT("shin"), TEXT("thigh"), FVector(1.2, 6.2, 10.5));
		AddPair(Rig, TEXT("foot"), TEXT("shin"), FVector(0, 6.5, 3));
		AddPair(Rig, TEXT("upperarm"), TEXT("chest"), FVector(0, 13, 37), true);
		AddPair(Rig, TEXT("forearm"), TEXT("upperarm"), FVector(-1, 17, 25.5));
		AddPair(Rig, TEXT("hand"), TEXT("forearm"), FVector(2, 17.5, 14));
		return Rig;
	}

	FMonsterRig FenrirRig()
	{
		FMonsterRig Rig;
		Rig.Add(TEXT("root"), NAME_None, FVector::ZeroVector);
		Rig.Add(TEXT("pelvis"), TEXT("root"), FVector(-12, 0, 25));
		Rig.Add(TEXT("spine"), TEXT("pelvis"), FVector(-5, 0, 26));
		Rig.Add(TEXT("chest"), TEXT("spine"), FVector(4, 0, 26));
		Rig.Add(TEXT("neck"), TEXT("chest"), FVector(12, 0, 28));
		Rig.Add(TEXT("head"), TEXT("neck"), FVector(20, 0, 34));
		Rig.Add(TEXT("jaw"), TEXT("head"), FVector(22, 0, 32));
		Rig.Add(TEXT("tail_1"), TEXT("pelvis"), FVector(-16, 0, 25));
		Rig.Add(TEXT("tail_2"), TEXT("tail_1"), FVector(-20, 0, 22));
		Rig.Add(TEXT("tail_3"), TEXT("tail_2"), FVector(-23, 0, 18));
		Rig.Add(TEXT("tail_4"), TEXT("tail_3"), FVector(-25, 0, 14));
		AddPair(Rig, TEXT("upperarm"), TEXT("chest"), FVector(12, 3.4, 19.5), true);
		AddPair(Rig, TEXT("forearm"), TEXT("upperarm"), FVector(8.5, 3.6, 13));
		AddPair(Rig, TEXT("paw"), TEXT("forearm"), FVector(9.5, 3.6, 3.2));
		AddPair(Rig, TEXT("thigh"), TEXT("pelvis"), FVector(-12, 3.2, 22), true);
		AddPair(Rig, TEXT("shin"), TEXT("thigh"), FVector(-8.5, 3.8, 13.5));
		AddPair(Rig, TEXT("hock"), TEXT("shin"), FVector(-15, 3.6, 7.2));
		AddPair(Rig, TEXT("toes"), TEXT("hock"), FVector(-13, 3.6, 1.2));
		return Rig;
	}
}
