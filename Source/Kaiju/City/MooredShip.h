#pragma once

#include "City/SeenThrough.h"
#include "GameFramework/Actor.h"
#include "MooredShip.generated.h"

class UStaticMesh;
class UStaticMeshComponent;
struct FCityEvent;

/** One way in which something gives: it swings to and fro until it is calm again. */
struct KAIJU_API FSwing
{
	double Off = 0.0;
	double Speed = 0.0;

	/** Hard enough to get this far away from where it would be at rest */
	void Push(double Far, double Period);
	void Advance(double Period, double Dt);
	bool IsCalm() const { return FMath::Abs(Off) < 0.01 && FMath::Abs(Speed) < 0.01; }
};

/**
 * A ship at its berth. No giant gets through it and none sinks it: it heels over under a blow, strains at its lines and comes back.
 * What stops a giant stays where it is meanwhile.
 */
UCLASS()
class KAIJU_API AMooredShip : public AActor
{
	GENERATED_BODY()

public:
	AMooredShip();

	/** Bow at +X, origin at the waterline */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Ship")
	TObjectPtr<UStaticMesh> Mesh;

	/** What a giant runs into, in metres from the origin */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Ship")
	TArray<FBox> Walls;

	/** Seconds to heel over and come back */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Ship")
	float Period = 7.f;

	/** Degrees for every m/s of a blow, and never more than the most */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Ship")
	float Heel = 0.13f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Ship")
	float MostHeel = 6.f;

	/** Metres to the side for every m/s */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Ship")
	float Give = 0.03f;

	/** Metres. The nearest part of its walls. */
	FVector2D Nearest(const FVector2D& To) const;
	/** A blow, a body or a crane, with this many m/s behind it. Metres. */
	void Strike(const FVector& Place, const FVector2D& Way, double Push);
	/** Only makes it swing, and the water with it. */
	void Rock(const FVector2D& From, const FVector2D& Way, double Push);
	double GetHeel() const { return Roll.Off; }

	/** For one of the two players: 0 is solid, 1 is gone */
	void SetFade(int32 Viewer, double Fade);

	virtual void OnConstruction(const FTransform& Transform) override;
	virtual void BeginPlay() override;
	virtual void Tick(float DeltaTime) override;

private:
	void React(const FCityEvent& Event);

	UPROPERTY()
	TObjectPtr<UStaticMeshComponent> Body;

	FSeenThrough Seen;
	FSwing Roll;
	FSwing Drift;
	double LastGroan = -100.0;
};
