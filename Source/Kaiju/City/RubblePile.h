#pragma once

#include "Components/PrimitiveComponent.h"
#include "GameFramework/Actor.h"
#include "RubblePile.generated.h"

class UBodySetup;
class UStaticMesh;
class UStaticMeshComponent;

/** The smooth shape giants walk over; the broken slabs on top of it are only to look at. */
UCLASS()
class KAIJU_API UMoundComponent : public UPrimitiveComponent
{
	GENERATED_BODY()

public:
	UMoundComponent();
	/** Metres */
	void SetSize(const FVector& InSize);
	const FVector& GetSize() const { return Size; }
	virtual UBodySetup* GetBodySetup() override { return Shape; }
	virtual FBoxSphereBounds CalcBounds(const FTransform& LocalToWorld) const override;

private:
	FVector Size = FVector(30.0, 24.0, 4.0);
	UPROPERTY()
	TObjectPtr<UBodySetup> Shape;
};

/** What stays where a building came down: a ramp, a bit of cover, a blocked street, and one meal for Golem. */
UCLASS()
class KAIJU_API ARubblePile : public AActor
{
	GENERATED_BODY()

public:
	ARubblePile();
	static ARubblePile* Spawn(UWorld& World, UStaticMesh* Mesh, const FVector& Where, double Yaw, double Scale);

	/** Metres */
	const FVector& GetSize() const { return Mound->GetSize(); }

private:
	UPROPERTY()
	TObjectPtr<UMoundComponent> Mound;
	UPROPERTY()
	TObjectPtr<UStaticMeshComponent> Look;
};
