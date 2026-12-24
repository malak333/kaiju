#include "Monster/MonsterCharacter.h"
#include "Combat/KaijuCombatSubsystem.h"
#include "Components/CapsuleComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "KaijuUnits.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Monster/MonsterData.h"
#include "Monster/MonsterMovementComponent.h"
#include "UObject/ConstructorHelpers.h"

AMonsterCharacter::AMonsterCharacter(const FObjectInitializer& ObjectInitializer)
	: Super(ObjectInitializer.SetDefaultSubobjectClass<UMonsterMovementComponent>(ACharacter::CharacterMovementComponentName))
{
	static ConstructorHelpers::FObjectFinder<UStaticMesh> Cube(TEXT("/Engine/BasicShapes/Cube.Cube"));
	static ConstructorHelpers::FObjectFinder<UMaterialInterface> Gray(TEXT("/Engine/BasicShapes/BasicShapeMaterial.BasicShapeMaterial"));
	BoxMesh = Cube.Object;
	BoxMaterial = Gray.Object;

	PrimaryActorTick.bCanEverTick = true;
	Body = CreateDefaultSubobject<USceneComponent>(TEXT("Body"));
	Body->SetupAttachment(GetCapsuleComponent());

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

	UMaterialInstanceDynamic* Paint = UMaterialInstanceDynamic::Create(BoxMaterial, this);
	Paint->SetVectorParameterValue(TEXT("Color"), Data->Color);
	for (const FMonsterBox& Box : Data->Boxes)
	{
		UStaticMeshComponent* Part = NewObject<UStaticMeshComponent>(this);
		Part->SetStaticMesh(BoxMesh);
		Part->SetMaterial(0, Paint);
		Part->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		Part->SetupAttachment(Body);
		// The engine's cube is one metre wide.
		Part->SetRelativeTransform(FTransform(FQuat::Identity, Box.Center * Kaiju::Metre, Box.Size));
		Part->RegisterComponent();
	}
}

UMonsterMovementComponent* AMonsterCharacter::GetMonsterMovement() const
{
	return CastChecked<UMonsterMovementComponent>(GetCharacterMovement());
}

FVector AMonsterCharacter::GetFeet() const
{
	return GetActorLocation() - FVector(0, 0, GetCapsuleComponent()->GetScaledCapsuleHalfHeight());
}

void AMonsterCharacter::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	const FMonsterFight& Fight = GetMonsterMovement()->GetFight();
	const bool bFrozen = Fight.Pause > 0.0;
	if (!bFrozen)
	{
		Body->SetRelativeRotation(FMath::RInterpTo(Body->GetRelativeRotation(), Pose(), DeltaSeconds, 25.f));
	}
	// A shiver while both are frozen makes the blow read as hard.
	const FVector Shiver = bFrozen ? FMath::VRand() * 0.3 * Kaiju::Metre : FVector::ZeroVector;
	Body->SetRelativeLocation(FVector(Shiver.X, Shiver.Y, -GetCapsuleComponent()->GetScaledCapsuleHalfHeight()));
}

FRotator AMonsterCharacter::Pose() const
{
	const UMonsterMovementComponent& Movement = *GetMonsterMovement();
	const FMonsterFight& Fight = Movement.GetFight();
	switch (Fight.State)
	{
	case EMonsterState::Attacking:
		if (const FMonsterStrike* Strike = Fight.Strike(Movement.GetFightStats()))
		{
			const double Time = Fight.StrikeTime;
			if (Time < Strike->WindUp)
			{
				// Fast at first, so the press shows at once.
				return Strike->WindUpPose * (1.0 - FMath::Cube(1.0 - Time / Strike->WindUp));
			}
			const double Blow = FMath::Clamp((Time - Strike->WindUp) / Strike->Active, 0.0, 1.0);
			const double Back = FMath::Clamp((Time - Strike->WindUp - Strike->Active) / Strike->Recovery, 0.0, 1.0);
			return (Strike->WindUpPose + (Strike->StrikePose - Strike->WindUpPose) * Blow) * (1.0 - FMath::SmoothStep(0.0, 1.0, Back));
		}
		return FRotator::ZeroRotator;
	case EMonsterState::Flinching:
		return FRotator(8, 0, 0);
	case EMonsterState::Shoved:
		return FRotator(12, 0, 0);
	case EMonsterState::Launched:
	{
		// Thrown over backwards, whichever way it faces.
		const FVector Way = GetActorRotation().UnrotateVector(GetVelocity().GetSafeNormal2D());
		return FRotator(-55.0 * Way.X, 0.0, 55.0 * Way.Y);
	}
	default:
		return FRotator::ZeroRotator;
	}
}

void AMonsterCharacter::UnPossessed()
{
	Super::UnPossessed();
	GetMonsterMovement()->SetSprint(false);
}

void AMonsterCharacter::FellOutOfWorld(const UDamageType& DamageType)
{
	GetMonsterMovement()->Velocity = FVector::ZeroVector;
	SetActorLocation(Home.GetLocation(), false, nullptr, ETeleportType::TeleportPhysics);
}
