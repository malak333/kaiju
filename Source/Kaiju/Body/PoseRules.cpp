#include "Body/PoseRules.h"

namespace
{
	/** A leg never gets quite straight. */
	constexpr double Straightest = 0.996;

	struct FLeg
	{
		int32 Upper, Lower, Foot, Toes;
		/** Where the foot bone ends: the toe joint, or the point on the sole it rolls over */
		FVector Tip;
		FVector Home;
	};

	FLeg LegOf(const FMonsterRig& Rig, const FMonsterLeg& Leg)
	{
		FLeg Out;
		Out.Upper = Rig.Find(Leg.Bones[0]);
		Out.Lower = Rig.Find(Leg.Bones[1]);
		Out.Foot = Rig.Find(Leg.Bones[2]);
		Out.Toes = Leg.Bones.Num() > 3 ? Rig.Find(Leg.Bones[3]) : INDEX_NONE;
		Out.Home = KaijuRules::HomeOf(Rig, Leg);
		Out.Tip = Out.Toes != INDEX_NONE ? Rig.Joints[Out.Toes] : Out.Home + FVector(Leg.Toe, 0, 0);
		return Out;
	}

	/** The turn that takes one bone direction to another while keeping the bend on the same side. */
	FQuat Aim(const FVector& RestWay, const FVector& RestBend, const FVector& Way, const FVector& Bend)
	{
		const FQuat From = FRotationMatrix::MakeFromXY(RestWay, RestBend).ToQuat();
		const FQuat To = FRotationMatrix::MakeFromXY(Way, Bend).ToQuat();
		return (To * From.Inverse()).GetNormalized();
	}

	void RunTree(const FMonsterRig& Rig, const FPoseLayer& Layer, const FTransform& Root, const FVector& Shift, FMonsterStance& Out)
	{
		const int32 Num = Rig.Joints.Num();
		Out.Turns.SetNum(Num);
		Out.Joints.SetNum(Num);
		for (int32 I = 0; I < Num; ++I)
		{
			const int32 Parent = Rig.Parents[I];
			if (Parent == INDEX_NONE)
			{
				Out.Turns[I] = Root.GetRotation() * Layer.Turns[I];
				Out.Joints[I] = Root.TransformPosition(Rig.Joints[I]);
				continue;
			}
			Out.Turns[I] = Out.Turns[Parent] * Layer.Turns[I];
			Out.Joints[I] = Out.Joints[Parent] + Out.Turns[Parent].RotateVector(Rig.Joints[I] - Rig.Joints[Parent]);
			if (Rig.Parents[Parent] == INDEX_NONE)
			{
				Out.Joints[I] += Root.GetRotation().RotateVector(Shift);
			}
		}
	}
}

FMonsterPose KaijuRules::Mirror(const FMonsterPose& Pose)
{
	FMonsterPose Out;
	Out.Shift = Pose.Shift * FVector(1, -1, 1);
	for (const TPair<FName, FRotator>& Bone : Pose.Bones)
	{
		FString Name = Bone.Key.ToString();
		if (Name.EndsWith(TEXT("_l")) || Name.EndsWith(TEXT("_r")))
		{
			Name = Name.LeftChop(1) + (Name.EndsWith(TEXT("_l")) ? TEXT("r") : TEXT("l"));
		}
		Out.Bones.Add(*Name, FRotator(Bone.Value.Pitch, -Bone.Value.Yaw, -Bone.Value.Roll));
	}
	return Out;
}

FPoseLayer KaijuRules::ToLayer(const FMonsterRig& Rig, const FMonsterPose& Pose)
{
	FPoseLayer Layer;
	Layer.Reset(Rig.Names.Num());
	Layer.Shift = Pose.Shift;
	for (const TPair<FName, FRotator>& Bone : Pose.Bones)
	{
		const int32 Index = Rig.Find(Bone.Key);
		if (Index != INDEX_NONE)
		{
			Layer.Turns[Index] = Bone.Value.Quaternion();
		}
	}
	return Layer;
}

FPoseLayer KaijuRules::BlendLayers(const FPoseLayer& A, const FPoseLayer& B, double Share)
{
	FPoseLayer Out = A;
	for (int32 I = 0; I < Out.Turns.Num(); ++I)
	{
		Out.Turns[I] = FQuat::Slerp(A.Turns[I], B.Turns[I], Share);
	}
	Out.Shift = FMath::Lerp(A.Shift, B.Shift, Share);
	return Out;
}

FVector KaijuRules::HomeOf(const FMonsterRig& Rig, const FMonsterLeg& Leg)
{
	const FVector Joint = Rig.Joints[Rig.Find(Leg.Bones.Last())];
	return FVector(Joint.X, Joint.Y, 0.0);
}

void KaijuRules::SolveStance(const FMonsterRig& Rig, const FMonsterBodyStats& Stats, const FPoseLayer& Layer, const FTransform& Root,
	TConstArrayView<FStanceFoot> Feet, double OnFeet, FMonsterStance& Out)
{
	struct FTarget
	{
		FLeg Leg;
		FVector Glide = FVector::ZeroVector;
		FQuat Foot = FQuat::Identity;
		FQuat Flat = FQuat::Identity;
		/** Where the ankle and the toe joint have to be */
		FVector Ankle = FVector::ZeroVector;
		FVector Tip = FVector::ZeroVector;
		double Upper = 0.0;
		double Lower = 0.0;
	};
	TArray<FTarget, TInlineAllocator<4>> Targets;
	for (int32 I = 0; I < Feet.Num(); ++I)
	{
		const FStanceFoot& Foot = Feet[I];
		FTarget& To = Targets.AddDefaulted_GetRef();
		To.Leg = LegOf(Rig, Stats.Legs[I]);
		const FLeg& Leg = To.Leg;
		To.Upper = FVector::Dist(Rig.Joints[Leg.Upper], Rig.Joints[Leg.Lower]);
		To.Lower = FVector::Dist(Rig.Joints[Leg.Lower], Rig.Joints[Leg.Foot]);

		// Behind the body the heel comes up and the foot rolls over its toes, which stay put.
		const double Ahead = (Foot.Place.X - Leg.Home.X) / Stats.Gait.MostReach;
		const double Roll = Stats.HeelRise * FMath::SmoothStep(0.1, 1.1, -Ahead) + Stats.Droop * Foot.Raised;
		To.Flat = FRotator(-Stats.Droop * Foot.Raised, Foot.Yaw, 0.0).Quaternion();
		To.Foot = FRotator(-Roll, Foot.Yaw, 0.0).Quaternion();
		To.Tip = Foot.Place + FRotator(0.0, Foot.Yaw, 0.0).RotateVector(Leg.Tip - Leg.Home);
		To.Ankle = To.Tip + To.Foot.RotateVector(Rig.Joints[Leg.Foot] - Leg.Tip);
		To.Glide = FVector(FMath::Clamp(Foot.Place.X - Leg.Home.X, -Stats.Gait.MostReach, Stats.Gait.MostReach) * Stats.Legs[I].Glide, 0.0, 0.0);
	}

	FPoseLayer Pose = Layer;
	FVector Shift = Layer.Shift;
	const int32 Hips = Rig.Find(TEXT("pelvis"));
	RunTree(Rig, Pose, Root, Shift, Out);

	// How far each end of the body has to come down for its feet to reach.
	double Tip = 0.0;
	for (int32 Round = 0; Round < 4 && OnFeet > 0.0; ++Round)
	{
		double Down[2] = { 0.0, 0.0 };
		double FrontX = 0.0;
		bool bFronts = false;
		for (int32 I = 0; I < Targets.Num(); ++I)
		{
			const FTarget& To = Targets[I];
			const bool bFront = Stats.Legs[I].bFront;
			const FVector Hip = Out.Joints[To.Leg.Upper] + Out.Turns[Rig.Parents[To.Leg.Upper]].RotateVector(To.Glide);
			const double Long = (To.Upper + To.Lower) * Straightest;
			const double Flat = FMath::Min(FVector::Dist2D(Hip, To.Ankle), Long * 0.98);
			const double Highest = To.Ankle.Z + FMath::Sqrt(Long * Long - Flat * Flat);
			Down[bFront] = FMath::Max(Down[bFront], (Hip.Z - Highest) * Feet[I].Load * OnFeet);
			FrontX = bFront ? Hip.X : FrontX;
			bFronts |= bFront;
		}
		if (Down[0] < 1e-4 && Down[1] < 1e-4)
		{
			break;
		}
		Shift.Z -= Down[0];
		if (bFronts && Hips != INDEX_NONE)
		{
			// Lowering the hips already lowers the chest; the rest tips the back.
			Tip += FMath::RadiansToDegrees(FMath::Atan2(Down[1] - Down[0], FMath::Max(1.0, FrontX - Out.Joints[Hips].X)));
			Tip = FMath::Clamp(Tip, -20.0, 20.0);
			Pose.Turns[Hips] = FRotator(-Tip, 0.0, 0.0).Quaternion() * Layer.Turns[Hips];
		}
		RunTree(Rig, Pose, Root, Shift, Out);
	}
	if (OnFeet <= 0.0)
	{
		return;
	}

	for (int32 I = 0; I < Targets.Num(); ++I)
	{
		const FTarget& To = Targets[I];
		const FLeg& Leg = To.Leg;
		const FVector Hip = Out.Joints[Leg.Upper] + Out.Turns[Rig.Parents[Leg.Upper]].RotateVector(To.Glide) * OnFeet;
		const FVector Ankle = FMath::Lerp(Out.Joints[Leg.Foot], To.Ankle, OnFeet);

		const FVector RestHip = Rig.Joints[Leg.Upper];
		const FVector RestKnee = Rig.Joints[Leg.Lower];
		const FVector RestAnkle = Rig.Joints[Leg.Foot];
		const FVector RestLine = (RestAnkle - RestHip).GetSafeNormal();
		const FVector RestBend = ((RestKnee - RestHip) - RestLine * ((RestKnee - RestHip) | RestLine)).GetSafeNormal();

		const FVector Way = (Ankle - Hip).GetSafeNormal(UE_DOUBLE_SMALL_NUMBER, FVector::DownVector);
		const double Far = FMath::Clamp(FVector::Dist(Hip, Ankle), FMath::Abs(To.Upper - To.Lower) + 0.01, (To.Upper + To.Lower) * 0.9999);
		// The knee points between where the hips and the foot face.
		const FQuat Facing = FQuat::Slerp(Out.Turns[Rig.Parents[Leg.Upper]], To.Flat, 0.5 * OnFeet);
		FVector Bend = Facing.RotateVector(RestBend);
		Bend = (Bend - Way * (Bend | Way)).GetSafeNormal(UE_DOUBLE_SMALL_NUMBER, FVector::ForwardVector);

		const double Along = (Far * Far + To.Upper * To.Upper - To.Lower * To.Lower) / (2.0 * Far);
		const double Out2 = FMath::Sqrt(FMath::Max(0.0, To.Upper * To.Upper - Along * Along));
		const FVector Knee = Hip + Way * Along + Bend * Out2;
		const FVector End = Hip + Way * Far;

		Out.Joints[Leg.Upper] = Hip;
		Out.Joints[Leg.Lower] = Knee;
		Out.Turns[Leg.Upper] = Aim(RestKnee - RestHip, RestBend, Knee - Hip, Bend);
		Out.Turns[Leg.Lower] = Aim(RestAnkle - RestKnee, RestBend, End - Knee, Bend);
		Out.Turns[Leg.Foot] = FQuat::Slerp(Out.Turns[Leg.Foot], To.Foot, OnFeet);
		Out.Joints[Leg.Foot] = End;
		if (Leg.Toes != INDEX_NONE)
		{
			Out.Turns[Leg.Toes] = FQuat::Slerp(Out.Turns[Leg.Toes], To.Flat, OnFeet);
			Out.Joints[Leg.Toes] = End + Out.Turns[Leg.Foot].RotateVector(Rig.Joints[Leg.Toes] - RestAnkle);
		}
	}
}

FVector KaijuRules::SoleOf(const FMonsterRig& Rig, const FMonsterLeg& Leg, const FMonsterStance& Stance)
{
	const FLeg Bones = LegOf(Rig, Leg);
	// The point the foot rolls over, brought back to where the middle of the foot stands.
	const FVector Tip = Stance.Joints[Bones.Foot] + Stance.Turns[Bones.Foot].RotateVector(Bones.Tip - Rig.Joints[Bones.Foot]);
	const double Yaw = Stance.Turns[Bones.Foot].Rotator().Yaw;
	return Tip - FRotator(0.0, Yaw, 0.0).RotateVector(Bones.Tip - Bones.Home);
}
