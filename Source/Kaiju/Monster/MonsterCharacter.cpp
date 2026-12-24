#include "Monster/MonsterCharacter.h"
#include "Body/MonsterBodyComponent.h"
#include "Combat/KaijuCombatSubsystem.h"
#include "Components/CapsuleComponent.h"
#include "Engine/World.h"
#include "KaijuUnits.h"
#include "Monster/MonsterData.h"
#include "Monster/MonsterMovementComponent.h"

AMonsterCharacter::AMonsterCharacter(const FObjectInitializer& ObjectInitializer)
	: Super(ObjectInitializer.SetDefaultSubobjectClass<UMonsterMovementComponent>(ACharacter::CharacterMovementComponentName))
{
	Body = CreateDefaultSubobject<UMonsterBodyComponent>(TEXT("Body"));
	Body->SetupAttachment(GetCapsuleComponent());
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

UMonsterMovementComponent* AMonsterCharacter::GetMonsterMovement() const
{
	return CastChecked<UMonsterMovementComponent>(GetCharacterMovement());
}

FVector AMonsterCharacter::GetFeet() const
{
	return GetActorLocation() - FVector(0, 0, GetCapsuleComponent()->GetScaledCapsuleHalfHeight());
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
