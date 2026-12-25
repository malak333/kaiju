#include "City/BackdropPiece.h"
#include "Components/BoxComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"

ABackdropPiece::ABackdropPiece()
{
	Body = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("Body"));
	SetRootComponent(Body);
	Body->SetMobility(EComponentMobility::Static);
	Body->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	Body->bReceivesDecals = false;
	Box = CreateDefaultSubobject<UBoxComponent>(TEXT("Box"));
	Box->SetupAttachment(Body);
	Box->SetMobility(EComponentMobility::Static);
	Box->SetCollisionProfileName(TEXT("Building"));
	Box->SetCollisionEnabled(ECollisionEnabled::QueryOnly);
	Box->SetGenerateOverlapEvents(false);
}

void ABackdropPiece::OnConstruction(const FTransform& Transform)
{
	Super::OnConstruction(Transform);
	Body->SetStaticMesh(Mesh);
	if (Mesh)
	{
		const FBoxSphereBounds Bounds = Mesh->GetBounds();
		Box->SetBoxExtent(Bounds.BoxExtent);
		Box->SetRelativeLocation(Bounds.Origin);
	}
	// The same slots as in ADestructibleBuilding
	Body->SetDefaultCustomPrimitiveDataFloat(2, Tint.R);
	Body->SetDefaultCustomPrimitiveDataFloat(3, Tint.G);
	Body->SetDefaultCustomPrimitiveDataFloat(4, Tint.B);
}

void ABackdropPiece::SetFade(int32 Viewer, double Fade)
{
	Seen.Fades[Viewer] = Fade;
	if (Mesh)
	{
		Seen.Show(*Body, [this](int32 Slot) { return Mesh->GetMaterial(Slot); });
	}
}
