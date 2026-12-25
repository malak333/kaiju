#include "Monster/MonsterCharacter.h"
#include "Body/MonsterBodyComponent.h"
#include "Combat/KaijuCombatSubsystem.h"
#include "Components/CapsuleComponent.h"
#include "Engine/World.h"
#include "KaijuUnits.h"
#include "Monster/MonsterData.h"
#include "Monster/MonsterMovementComponent.h"
#include "Rules/LyingRules.h"

namespace
{
	/** Metres from the joint of a head to the tip of its nose */
	constexpr double Snout = 11.0;
}

AMonsterCharacter::AMonsterCharacter(const FObjectInitializer& ObjectInitializer)
	: Super(ObjectInitializer.SetDefaultSubobjectClass<UMonsterMovementComponent>(ACharacter::CharacterMovementComponentName))
{
	Body = CreateDefaultSubobject<UMonsterBodyComponent>(TEXT("Body"));
	Body->SetupAttachment(GetCapsuleComponent());
	// UKaijuSky has a light just for monsters.
	Body->LightingChannels.bChannel1 = true;
	// The body shows where the movement ended up this frame, not the last one.
	Body->AddTickPrerequisiteComponent(GetCharacterMovement());

	bUseControllerRotationYaw = false;
	GetCapsuleComponent()->CanCharacterStepUpOn = ECB_No;
}

AMonsterCharacter* AMonsterCharacter::SpawnStanding(UWorld& World, UMonsterData& Data, const FVector& Feet, double Yaw)
{
	// A little above the ground, so it settles onto it and never starts inside it.
	const FTransform Where(FRotator(0.0, Yaw, 0.0), Feet + FVector(0, 0, (Data.Height * 0.5 + 0.05) * Kaiju::Metre));
	AMonsterCharacter* Monster = World.SpawnActorDeferred<AMonsterCharacter>(StaticClass(), Where, nullptr, nullptr,
		ESpawnActorCollisionHandlingMethod::AlwaysSpawn);
	if (Monster)
	{
		Monster->ApplyData(Data);
		Monster->Home = Where;
		Monster->FinishSpawning(Where);
		Monster->GetMonsterMovement()->SetHeading(Yaw);
		if (UKaijuCombatSubsystem* Combat = World.GetSubsystem<UKaijuCombatSubsystem>())
		{
			Combat->Join(*Monster);
		}
	}
	return Monster;
}

void AMonsterCharacter::ApplyData(UMonsterData& InData)
{
	Data = &InData;
	Health = Data->Health;
	const double HalfHeight = Data->Height * 0.5 * Kaiju::Metre;
	GetCapsuleComponent()->SetCapsuleSize(Data->Radius * Kaiju::Metre, HalfHeight);
	GetMonsterMovement()->ApplyData(*Data);

	Body->SetRelativeLocation(FVector(0, 0, -HalfHeight));
	Body->ApplyData(*Data);
}

double AMonsterCharacter::GetHealthShare() const
{
	return Data ? Health / FMath::Max(1.0, (double)Data->Health) : 0.0;
}

void AMonsterCharacter::Heal(double Points)
{
	Health = FMath::Min((double)Data->Health, Health + Points);
}

void AMonsterCharacter::Fall()
{
	Health = 0.0;
	GetMonsterMovement()->Fall();
}

void AMonsterCharacter::Rise(double HealthShare)
{
	Health = Data->Health * HealthShare;
	bEnraged = true;
	GetMonsterMovement()->Rise();
}

UMonsterMovementComponent* AMonsterCharacter::GetMonsterMovement() const
{
	return CastChecked<UMonsterMovementComponent>(GetCharacterMovement());
}

FVector AMonsterCharacter::GetFeet() const
{
	return GetActorLocation() - FVector(0, 0, GetCapsuleComponent()->GetScaledCapsuleHalfHeight());
}

TArray<FVector> AMonsterCharacter::GetJoints() const
{
	const FTransform Place(FRotator(0.0, GetActorRotation().Yaw, 0.0), GetFeet());
	TArray<FVector> Joints;
	for (const FVector& Joint : Body->GetMotion().GetStance().Joints)
	{
		Joints.Add(Place.TransformPosition(Joint * Kaiju::Metre));
	}
	return Joints;
}

FLyingBody AMonsterCharacter::GetLying() const
{
	FLyingBody Lying;
	Lying.Middle = FVector2D(GetFeet()) / Kaiju::Metre;
	const FMonsterRig& Rig = Body->GetMotion().GetRig();
	const TArray<FVector>& Joints = Body->GetMotion().GetStance().Joints;
	const FTransform Here(FRotator(0.0, GetActorRotation().Yaw, 0.0), GetFeet() / Kaiju::Metre);
	for (int32 I = 1; I < Joints.Num(); ++I)
	{
		const FString Name = Rig.Names[I].ToString();
		TArray<FVector>& Places = Name.StartsWith(TEXT("forearm")) || Name.StartsWith(TEXT("hand")) || Name.StartsWith(TEXT("paw")) ? Lying.Arms : Lying.Trunk;
		const FVector& Joint = Joints[I];
		Places.Add(Here.TransformPosition(Joint));
		if (const int32 Parent = Rig.Parents[I]; Parent > 0)
		{
			Places.Add(Here.TransformPosition((Joint + Joints[Parent]) * 0.5));
			if (!Rig.Parents.Contains(I))
			{
				// Fingers, soles and the top of the head
				Places.Add(Here.TransformPosition(Joint * 1.5 - Joints[Parent] * 0.5));
			}
		}
	}
	if (const int32 Head = Rig.Find(TEXT("head")); Data && Data->Front > Data->Radius && Joints.IsValidIndex(Head))
	{
		// A wolf's nose is far in front of her last bone.
		Lying.Trunk.Add(Here.TransformPosition(Joints[Head] + Body->GetMotion().GetStance().Turns[Head].RotateVector(FVector(Snout, 0, 0))));
	}
	return Lying;
}

TOptional<FVector> AMonsterCharacter::GetMuzzle() const
{
	const FMonsterStance& Stance = Body->GetMotion().GetStance();
	const int32 Head = Body->GetMotion().GetRig().Find(TEXT("head"));
	if (!Data || Data->Front <= Data->Radius || !Stance.Joints.IsValidIndex(Head))
	{
		return {};
	}
	const FTransform Here(FRotator(0.0, GetActorRotation().Yaw, 0.0), GetFeet() / Kaiju::Metre);
	return Here.TransformPosition(Stance.Joints[Head] + Stance.Turns[Head].RotateVector(FVector(Snout, 0, 0)));
}

void AMonsterCharacter::StandOn(const AActor& Thing)
{
	FVector Middle, Extent;
	Thing.GetActorBounds(true, Middle, Extent);
	const double Top = Middle.Z + Extent.Z;
	const FCollisionShape Shape = GetCapsuleComponent()->GetCollisionShape();
	const FVector At = GetActorLocation();
	const FVector Above(At.X, At.Y, Top + Shape.GetCapsuleHalfHeight() + 10.0);
	FHitResult Hit;
	if (At.Z < Above.Z && GetWorld()->SweepSingleByObjectType(Hit, Above, At, FQuat::Identity, FCollisionObjectQueryParams(ECC_Rubble), Shape))
	{
		SetActorLocation(Hit.Location + FVector(0, 0, 2.0), false, nullptr, ETeleportType::TeleportPhysics);
	}
}

void AMonsterCharacter::UnPossessed()
{
	Super::UnPossessed();
	GetMonsterMovement()->SetSprint(false);
	GetMonsterMovement()->ReleaseAll();
}

void AMonsterCharacter::FellOutOfWorld(const UDamageType& DamageType)
{
	GetMonsterMovement()->Velocity = FVector::ZeroVector;
	SetActorLocation(Home.GetLocation(), false, nullptr, ETeleportType::TeleportPhysics);
}
