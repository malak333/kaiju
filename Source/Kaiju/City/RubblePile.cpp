#include "City/RubblePile.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "KaijuUnits.h"
#include "PhysicsEngine/BodySetup.h"

UMoundComponent::UMoundComponent()
{
	SetCollisionProfileName(TEXT("Rubble"));
	SetGenerateOverlapEvents(false);
	bHiddenInGame = true;
	CastShadow = false;
}

void UMoundComponent::SetSize(const FVector& InSize)
{
	Size = InSize;
	Shape = NewObject<UBodySetup>(this);
	Shape->CollisionTraceFlag = CTF_UseSimpleAsComplex;
	Shape->bNeverNeedsCookedCollisionData = false;
	FKConvexElem Hull;
	// Three rings, flatter towards the top, so a walk over it never meets a step.
	for (const FVector2D& Ring : { FVector2D(1.0, 0.0), FVector2D(0.62, 0.62), FVector2D(0.28, 1.0) })
	{
		for (int32 I = 0; I < 12; ++I)
		{
			const double Angle = I * UE_DOUBLE_TWO_PI / 12.0;
			Hull.VertexData.Add(FVector(FMath::Cos(Angle) * Size.X * 0.5 * Ring.X, FMath::Sin(Angle) * Size.Y * 0.5 * Ring.X, Size.Z * Ring.Y) * Kaiju::Metre);
		}
	}
	Hull.UpdateElemBox();
	Shape->AggGeom.ConvexElems.Add(Hull);
	Shape->InvalidatePhysicsData();
	Shape->CreatePhysicsMeshes();
	UpdateBounds();
	if (IsRegistered())
	{
		RecreatePhysicsState();
	}
}

FBoxSphereBounds UMoundComponent::CalcBounds(const FTransform& LocalToWorld) const
{
	return FBoxSphereBounds(FBox(FVector(-Size.X, -Size.Y, 0.0) * 0.5 * Kaiju::Metre, FVector(Size.X * 0.5, Size.Y * 0.5, Size.Z) * Kaiju::Metre)).TransformBy(LocalToWorld);
}

ARubblePile::ARubblePile()
{
	Mound = CreateDefaultSubobject<UMoundComponent>(TEXT("Mound"));
	SetRootComponent(Mound);
	Look = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("Look"));
	Look->SetupAttachment(Mound);
	Look->SetCollisionEnabled(ECollisionEnabled::NoCollision);
}

ARubblePile* ARubblePile::Spawn(UWorld& World, UStaticMesh* Mesh, const FVector& Where, double Yaw, double Scale)
{
	const FTransform At(FRotator(0.0, Yaw, 0.0), Where);
	ARubblePile* Pile = World.SpawnActorDeferred<ARubblePile>(StaticClass(), At, nullptr, nullptr, ESpawnActorCollisionHandlingMethod::AlwaysSpawn);
	FVector Size(30.0, 24.0, 4.0);
	if (Mesh)
	{
		// Inside the ragged edge, and under the slabs that stick out at the top.
		Size = Mesh->GetBounds().BoxExtent * 2.0 / Kaiju::Metre * FVector(0.95, 0.95, 0.7);
		Pile->Look->SetStaticMesh(Mesh);
		Pile->Look->SetRelativeScale3D(FVector(Scale));
	}
	Pile->Mound->SetSize(Size * Scale);
	Pile->FinishSpawning(At);
	return Pile;
}
