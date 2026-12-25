#include "Body/MonsterBodyComponent.h"
#include "Effects/KaijuEffects.h"
#include "Engine/SkeletalMesh.h"
#include "Engine/World.h"
#include "Kaiju.h"
#include "KaijuUnits.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterData.h"
#include "Monster/MonsterMovementComponent.h"

UMonsterBodyComponent::UMonsterBodyComponent(const FObjectInitializer& ObjectInitializer)
	: Super(ObjectInitializer)
{
	PrimaryComponentTick.bCanEverTick = true;
	// After the fight: that can still move a monster, and planted feet have to know.
	PrimaryComponentTick.TickGroup = TG_PostUpdateWork;
	SetCollisionEnabled(ECollisionEnabled::NoCollision);
	// A thrown body lies outside the space it stands in.
	BoundsScale = 2.f;
}

void UMonsterBodyComponent::ApplyData(const UMonsterData& InData)
{
	Data = &InData;
	bStarted = false;
	RestTurns.Reset();
	SetSkinnedAssetAndUpdate(InData.Mesh);
}

FBodyInput UMonsterBodyComponent::Look() const
{
	const AMonsterCharacter& Monster = *CastChecked<AMonsterCharacter>(GetOwner());
	const UMonsterMovementComponent& Movement = *Monster.GetMonsterMovement();
	FBodyInput Input;
	Input.Feet = Monster.GetFeet() / Kaiju::Metre;
	Input.Yaw = Monster.GetActorRotation().Yaw;
	Input.Velocity = Movement.Velocity / Kaiju::Metre;
	Input.Height = Data->Height;
	Input.bOnGround = Movement.IsMovingOnGround();
	Input.bLeaps = Movement.IsLeaping();
	Input.bDragged = Movement.IsDragged();
	Input.bLifted = Movement.GetFight().State == EMonsterState::Held && !Input.bDragged;
	Input.DragWay = Input.bDragged ? Movement.GetHolder()->GetActorForwardVector() : FVector::ForwardVector;
	Input.GripSide = Movement.GetRival() ? Movement.GetRival()->GetMonsterMovement()->GetHeldSide() : 1.0;
	Input.Rolled = Movement.GetRolled();
	Input.Anger = Movement.GetUnchained() > 0.0 ? 1.0 : Monster.IsEnraged() ? 0.8 : 0.0;
	return Input;
}

void UMonsterBodyComponent::TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* TickFunction)
{
	const AMonsterCharacter* Monster = Cast<AMonsterCharacter>(GetOwner());
	if (Monster && Data)
	{
		const UMonsterMovementComponent& Movement = *Monster->GetMonsterMovement();
		FBodyInput Input = Look();
		if (!bStarted)
		{
			FMonsterRig Rig = Data->MakeRig();
			if (const USkinnedAsset* Asset = GetSkinnedAsset())
			{
				// The mesh knows best where its own joints are.
				const FReferenceSkeleton& Skeleton = Asset->GetRefSkeleton();
				Rig = FMonsterRig();
				TArray<FTransform> Rest = Skeleton.GetRefBonePose();
				for (int32 I = 0; I < Rest.Num(); ++I)
				{
					const int32 Parent = Skeleton.GetParentIndex(I);
					Rest[I] = Parent == INDEX_NONE ? Rest[I] : Rest[I] * Rest[Parent];
					Rig.Add(Skeleton.GetBoneName(I), Parent == INDEX_NONE ? NAME_None : Skeleton.GetBoneName(Parent), Rest[I].GetLocation() / Kaiju::Metre);
					RestTurns.Add(Rest[I].GetRotation());
				}
				for (const FMonsterLeg& Leg : Data->Body.Legs)
				{
					for (const FName Bone : Leg.Bones)
					{
						if (Rig.Find(Bone) == INDEX_NONE)
						{
							UE_LOG(LogKaiju, Error, TEXT("%s has no bone %s"), *Asset->GetName(), *Bone.ToString());
							Data = nullptr;
							return;
						}
					}
				}
			}
			Motion.Start(Rig, Data->Body, Input);
			LastLived = Movement.GetLived();
			LastYaw = Input.Yaw;
			bStarted = true;
		}

		// A hit pause stops the monster's own clock, and the body with it.
		const double Dt = Movement.GetLived() - LastLived;
		LastLived = Movement.GetLived();
		if (Dt > 0.0)
		{
			Input.YawRate = FMath::FindDeltaAngleDegrees(LastYaw, Input.Yaw) / Dt;
			LastYaw = Input.Yaw;
			FBodyEvents Events;
			const FCollisionQueryParams Params(SCENE_QUERY_STAT(MonsterFoot), false, Monster);
			FCollisionObjectQueryParams Types(ECC_WorldStatic);
			Types.AddObjectTypesToQuery(ECC_Rubble);
			const auto Ground = [&](const FVector& At)
			{
				const FVector Top(At.X * Kaiju::Metre, At.Y * Kaiju::Metre, (Input.Feet.Z + Data->StepHeight) * Kaiju::Metre);
				FHitResult Hit;
				const FVector Bottom = Top - FVector(0, 0, Data->StepHeight * 2.0 * Kaiju::Metre);
				return GetWorld()->LineTraceSingleByObjectType(Hit, Top, Bottom, Types, Params) ? Hit.ImpactPoint.Z / Kaiju::Metre : Input.Feet.Z;
			};
			Motion.Step(Data->Body, Data->Fight, Movement.GetFight(), Input, Ground, Dt, Events);
			ShowPose();
			if (UKaijuEffects* Effects = GetWorld()->GetSubsystem<UKaijuEffects>())
			{
				Effects->ReactToBody(*Monster, Events);
			}
		}
		// A shiver while both are frozen makes the blow read as hard.
		const bool bFrozen = Movement.GetFight().Pause > 0.0;
		const FVector Shiver = bFrozen ? FMath::VRand() * 0.3 * Kaiju::Metre : FVector::ZeroVector;
		SetRelativeLocation(FVector(Shiver.X, Shiver.Y, -Data->Height * 0.5 * Kaiju::Metre));
	}
	Super::TickComponent(DeltaTime, TickType, TickFunction);
}

void UMonsterBodyComponent::ShowPose()
{
	const FMonsterStance& Stance = Motion.GetStance();
	if (!GetSkinnedAsset() || BoneSpaceTransforms.Num() != Stance.Turns.Num())
	{
		return;
	}
	TArray<FTransform, TInlineAllocator<32>> Placed;
	for (int32 I = 0; I < BoneSpaceTransforms.Num(); ++I)
	{
		const int32 Parent = Motion.GetRig().Parents[I];
		Placed.Emplace((Stance.Turns[I] * RestTurns[I]).GetNormalized(), Stance.Joints[I] * Kaiju::Metre);
		BoneSpaceTransforms[I] = Parent == INDEX_NONE ? Placed[I] : Placed[I].GetRelativeTransform(Placed[Parent]);
		BoneSpaceTransforms[I].NormalizeRotation();
	}
	MarkRefreshTransformDirty();
}
