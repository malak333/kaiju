#pragma once

#include "GameFramework/Actor.h"
#include "Rules/BuildingRules.h"
#include "DestructibleBuilding.generated.h"

class UBoxComponent;
class UBuildingData;
class UStaticMeshComponent;

/**
 * One building: what it is, how it stands, and what of it is visible. UKaijuCitySubsystem decides what happens to it;
 * this class only remembers and shows it.
 */
UCLASS()
class KAIJU_API ADestructibleBuilding : public AActor
{
	GENERATED_BODY()

public:
	ADestructibleBuilding();

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Building")
	TObjectPtr<UBuildingData> Data;

	/** Makes the same type taller or lower. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Building")
	float HeightScale = 1.f;

	/** Multiplies its walls. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Building")
	FLinearColor Tint = FLinearColor::White;

	/** For tests and for buildings made while playing. Centimetres. */
	static ADestructibleBuilding* Spawn(UWorld& World, UBuildingData& Data, const FVector& Where, double Yaw = 0.0);

	virtual void OnConstruction(const FTransform& Transform) override;
	virtual void BeginPlay() override;

	/** Metres */
	const FFootprint& GetFootprint() const { return Footprint; }
	EBuildingClass GetClassOf() const;
	double GetHeight() const;
	double GetCut() const;
	double GetGround() const { return GetActorLocation().Z / 100.0; }

	EBuildingState GetState() const { return State; }
	double GetHealth() const { return Health; }
	const FBuildingFall& GetFall() const { return Fall; }
	/** It already hit this one on its way down, or never will. */
	bool IsDoneWith(const AActor& Who) const;
	const FFallingPiece& GetPiece() const { return Piece; }
	/** Still something a blow or a body can hit */
	bool IsSolid() const { return State != EBuildingState::Rubble || bStump; }
	bool IsStanding() const { return State == EBuildingState::Intact || State == EBuildingState::Damaged; }

	/** Where the falling part is right now, for the pieces that take its place */
	FTransform GetTopTransform() const;
	/** Whether the part that is coming down is between two places, in centimetres. Its walls no longer stop anything. */
	bool TopIsBetween(const FVector& From, const FVector& To) const;

	/** The same goes for light when something is seen through, 0 to 1. */
	static void LetLightThrough(UPrimitiveComponent& Part, double Fade);
	/** 0 is solid, 1 is gone */
	void SetFade(const void* Viewer, double Fade);
	/** 0 to 1 of its windows */
	void BreakWindows(double Share);
	double GetWindows() const { return Windows; }

private:
	friend class UKaijuCitySubsystem;

	void ApplyData();
	void Show();
	void ShowFall();
	void SetNumber(int32 Slot, float Value);
	UStaticMeshComponent* MakePart(const TCHAR* Name);

	/** Given by the city: the same for the same map every time */
	int32 Id = INDEX_NONE;
	EBuildingState State = EBuildingState::Intact;
	double Health = 0.0;
	FFootprint Footprint;
	FBuildingFall Fall;
	FFallingPiece Piece;
	/** How many buildings had fallen in this chain, this one included */
	int32 Chain = 1;
	/** Everything this fall already met or crushed */
	TArray<TWeakObjectPtr<AActor>> Met;
	TWeakObjectPtr<ADestructibleBuilding> HeldBy;
	bool bStump = false;

	double Windows = 0.0;
	TArray<TPair<const void*, double>> Fades;
	bool bShownFaded = false;

	UPROPERTY()
	TObjectPtr<USceneComponent> Base;

	/** The whole building, and later its stump */
	UPROPERTY()
	TObjectPtr<UStaticMeshComponent> Body;

	/** The part that falls, turning about Hinge */
	UPROPERTY()
	TObjectPtr<USceneComponent> Hinge;

	UPROPERTY()
	TObjectPtr<UStaticMeshComponent> Top;

	UPROPERTY()
	TArray<TObjectPtr<UBoxComponent>> Walls;
};
