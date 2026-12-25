#pragma once

#include "City/SeenThrough.h"
#include "GameFramework/Actor.h"
#include "BackdropPiece.generated.h"

class UBoxComponent;
class UStaticMesh;
class UStaticMeshComponent;

/** Part of the city beyond the edge of the arena. Nobody gets there but the camera, and it sees through this as through any other house. */
UCLASS()
class KAIJU_API ABackdropPiece : public AActor
{
	GENERATED_BODY()

public:
	ABackdropPiece();

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Backdrop")
	TObjectPtr<UStaticMesh> Mesh;

	/** Multiplies its walls. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Backdrop")
	FLinearColor Tint = FLinearColor::White;

	virtual void OnConstruction(const FTransform& Transform) override;

	/** For one of the two players: 0 is solid, 1 is gone */
	void SetFade(int32 Viewer, double Fade);

private:
	FSeenThrough Seen;

	UPROPERTY()
	TObjectPtr<UStaticMeshComponent> Body;

	/** Only for the camera to find */
	UPROPERTY()
	TObjectPtr<UBoxComponent> Box;
};
