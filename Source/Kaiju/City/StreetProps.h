#pragma once

#include "GameFramework/Actor.h"
#include "StreetProps.generated.h"

class AMonsterCharacter;
class UInstancedStaticMeshComponent;
class UMaterialInterface;
class UStaticMesh;
struct FCityEvent;

UENUM(BlueprintType)
enum class EStreetPropUse : uint8
{
	/** Never moves: markings on the road, the city beyond the map */
	Fixed,
	/** Goes over when a giant walks into it */
	Tips,
	/** The same, and it steams until then */
	Steams
};

/** One kind of thing that stands around many times. */
USTRUCT(BlueprintType)
struct KAIJU_API FStreetPropKind
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Street")
	TObjectPtr<UStaticMesh> Mesh;

	/** Instead of the mesh's own first one. May stay empty. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Street")
	TObjectPtr<UMaterialInterface> Material;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Street")
	EStreetPropUse Use = EStreetPropUse::Tips;

	/** Metres. Tall things fall slower. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Street")
	float Height = 3.f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Street")
	bool bShadows = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Street")
	TArray<FTransform> Places;
};

/**
 * The small things of the city: lamps, trees, hydrants, signs. They stand by the hundred, stop nobody, and go over
 * under a giant. Only to look at: nothing in the fight depends on them.
 */
UCLASS()
class KAIJU_API AStreetProps : public AActor
{
	GENERATED_BODY()

public:
	AStreetProps();

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Street")
	TArray<FStreetPropKind> Kinds;

	/** How much of a look at something this wide and tall the standing trees and the like hide: 0 nothing, 1 all of it. Feet are where it stands. Metres. */
	static double Hides(const UWorld& World, const FVector& Eye, const FVector& Feet, double Wide, double Tall);
	/** Takes the trees away that Hides() would count, for good: for scenes that show one monster and nothing else. */
	static void ClearView(const UWorld& World, const FVector& Eye, const FVector& Feet, double Wide, double Tall);
	/** Takes lamps, signs and the like away from in front of a lens, for good. Leaves dissolve by themselves. Metres. */
	static void ClearLens(const UWorld& World, const FVector& Eye, double Radius);

	virtual void OnConstruction(const FTransform& Transform) override;
	virtual void BeginPlay() override;
	virtual void Tick(float DeltaTime) override;

private:
	struct FThing
	{
		int32 Kind = 0;
		int32 Index = 0;
		FVector2D Place = FVector2D::ZeroVector;
		/** How far it has gone over */
		FQuat Lean = FQuat::Identity;
		bool bBoard = false;
		bool bStands = true;
		/** For good, or while it is in front of a player's lens */
		bool bGone = false;
		bool bAway = false;
	};
	/** A player's lens, and which way his monster is. Metres. */
	struct FLook
	{
		FVector Eye = FVector::ZeroVector;
		FVector Way = FVector::ForwardVector;
	};
	struct FTipping
	{
		int32 Thing = 0;
		FVector Axis = FVector::RightVector;
		double Angle = 0.0;
		double Speed = 0.6;
	};

	/** Calls Do for everything bulky in front of something this wide and tall: which thing it is, and the shares of width and height it hides. */
	template <typename TDo>
	static void ForHiding(const UWorld& World, const FVector& Eye, const FVector& Feet, double Wide, double Tall, TDo&& Do);
	void Build();
	/** Everything within a radius, in metres, goes over, away from a point. */
	void TipAround(const FVector2D& From, double Radius, double Speed);
	/** Gone under a fallen building */
	void Bury(const FCityEvent& Event);
	void Hide(FThing& Thing);
	/** As it is now: upright, leaning, or not at all */
	void Show(const FThing& Thing, bool bMoves = false);
	/** The players' own cameras get their view cleared as well, but whatever was in it comes back when they have moved on. */
	void ClearOwnLenses();
	bool IsInTheWay(const FThing& Thing, const FLook& Look, double Room) const;
	void Steam(double Dt);

	static FIntPoint CellOf(const FVector2D& Place);
	template <typename TDo>
	void ForNear(const FVector2D& From, double Radius, TDo&& Do);

	UPROPERTY(Transient)
	TArray<TObjectPtr<UInstancedStaticMeshComponent>> Parts;

	TArray<FThing> Things;
	TMap<FIntPoint, TArray<int32>> Cells;
	TArray<FTipping> Tipping;
	TArray<int32> Away;
	TArray<TPair<int32, double>> Steaming;
	FRandomStream Random { 7 };
};
