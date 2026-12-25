#include "City/DestructibleBuilding.h"
#include "City/BuildingData.h"
#include "City/KaijuCitySubsystem.h"
#include "Components/BoxComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "KaijuUnits.h"

namespace
{
	/** What the city's materials read from a building. */
	enum ENumber : int32 { FadeNumber, WindowsNumber, TintNumber };
}

ADestructibleBuilding::ADestructibleBuilding()
{
	Base = CreateDefaultSubobject<USceneComponent>(TEXT("Base"));
	SetRootComponent(Base);
	Base->SetMobility(EComponentMobility::Static);
	Body = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("Body"));
	Body->SetupAttachment(Base);
	Body->SetMobility(EComponentMobility::Static);
	// Its boxes are what things run into.
	Body->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	Body->bReceivesDecals = false;
}

ADestructibleBuilding* ADestructibleBuilding::Spawn(UWorld& World, UBuildingData& Data, const FVector& Where, double Yaw)
{
	const FTransform At(FRotator(0.0, Yaw, 0.0), Where);
	ADestructibleBuilding* Building = World.SpawnActorDeferred<ADestructibleBuilding>(StaticClass(), At, nullptr, nullptr, ESpawnActorCollisionHandlingMethod::AlwaysSpawn);
	Building->Data = &Data;
	Building->FinishSpawning(At);
	return Building;
}

void ADestructibleBuilding::OnConstruction(const FTransform& Transform)
{
	Super::OnConstruction(Transform);
	if (Data)
	{
		Body->SetStaticMesh(Data->Intact);
		Body->SetRelativeScale3D(FVector(1.0, 1.0, HeightScale));
		SetNumber(TintNumber, Tint.R);
		SetNumber(TintNumber + 1, Tint.G);
		SetNumber(TintNumber + 2, Tint.B);
	}
}

void ADestructibleBuilding::BeginPlay()
{
	Super::BeginPlay();
	if (Data)
	{
		ApplyData();
		if (UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>())
		{
			City->Join(*this);
		}
	}
}

EBuildingClass ADestructibleBuilding::GetClassOf() const { return Data->Class; }
double ADestructibleBuilding::GetHeight() const { return Data->Height * HeightScale; }
double ADestructibleBuilding::GetCut() const { return Data->Cut * HeightScale; }

void ADestructibleBuilding::ApplyData()
{
	Footprint.Center = FVector2D(GetActorLocation()) / Kaiju::Metre;
	Footprint.Yaw = GetActorRotation().Yaw;
	Footprint.Half = Data->Size * 0.5;
	for (const FBuildingTier& Tier : Data->Tiers)
	{
		UBoxComponent* Box = NewObject<UBoxComponent>(this);
		Box->SetupAttachment(Base);
		Box->SetMobility(EComponentMobility::Movable);
		Box->SetBoxExtent(FVector(Tier.Size * 0.5, (Tier.Top - Tier.Bottom) * 0.5 * HeightScale) * Kaiju::Metre);
		Box->SetRelativeLocation(FVector(Tier.Center, (Tier.Top + Tier.Bottom) * 0.5 * HeightScale) * Kaiju::Metre);
		Box->SetCollisionProfileName(TEXT("Building"));
		Box->SetGenerateOverlapEvents(false);
		Box->CanCharacterStepUpOn = ECB_No;
		Box->RegisterComponent();
		Walls.Add(Box);
	}
}

UStaticMeshComponent* ADestructibleBuilding::MakePart(const TCHAR* Name)
{
	UStaticMeshComponent* Part = NewObject<UStaticMeshComponent>(this, Name);
	Part->SetMobility(EComponentMobility::Movable);
	Part->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	Part->bReceivesDecals = false;
	Part->SetupAttachment(Hinge);
	Part->SetRelativeScale3D(FVector(1.0, 1.0, HeightScale));
	Part->RegisterComponent();
	return Part;
}

void ADestructibleBuilding::LetLightThrough(UPrimitiveComponent& Part, double Fade)
{
	// Otherwise whoever is inside is a black shape in a black hole. The shadow on the street stays until the camera is inside, too.
	Part.SetAffectDistanceFieldLighting(Fade <= 0.0);
	Part.SetAffectDynamicIndirectLighting(Fade <= 0.0);
	Part.SetCastShadow(Fade <= 0.86);
}

void ADestructibleBuilding::Show()
{
	const bool bParted = State == EBuildingState::Falling || State == EBuildingState::Leaning;
	if (bParted && !Top)
	{
		Hinge = NewObject<USceneComponent>(this, TEXT("Hinge"));
		Hinge->SetMobility(EComponentMobility::Movable);
		Hinge->SetupAttachment(Base);
		Hinge->RegisterComponent();
		Top = MakePart(TEXT("Top"));
		Top->SetStaticMesh(Data->Top);
		const FVector2D Local = Footprint.ToLocal(Piece.Hinge);
		const FVector At = FVector(Local, GetCut()) * Kaiju::Metre;
		Hinge->SetRelativeLocation(At);
		Top->SetRelativeLocation(-At);
	}
	if (Top && !bParted)
	{
		Top->DestroyComponent();
		Hinge->DestroyComponent();
		Top = nullptr;
		Hinge = nullptr;
	}

	UStaticMesh* Wanted = State == EBuildingState::Intact ? Data->Intact : State == EBuildingState::Damaged ? Data->Damaged
		: bParted || bStump ? Data->Stump : nullptr;
	if (Body->GetStaticMesh() != Wanted)
	{
		// Buildings stand still until something hits them.
		Body->SetMobility(EComponentMobility::Movable);
		Body->EmptyOverrideMaterials();
		bShownFaded = false;
		Body->SetStaticMesh(Wanted);
	}

	// Weak buildings leave nothing to run into; the others keep their lowest floors.
	const bool bWhole = State == EBuildingState::Intact || State == EBuildingState::Damaged;
	const bool bLow = GetClassOf() != EBuildingClass::Weak && (bParted || bStump);
	for (int32 I = 0; I < Walls.Num(); ++I)
	{
		if (!bWhole && bLow && I == 0)
		{
			Walls[0]->SetBoxExtent(FVector(Footprint.Half, GetCut() * 0.5) * Kaiju::Metre);
			Walls[0]->SetRelativeLocation(FVector(0.0, 0.0, GetCut() * 0.5 * Kaiju::Metre));
		}
		Walls[I]->SetCollisionEnabled(bWhole || (bLow && I == 0) ? ECollisionEnabled::QueryAndPhysics : ECollisionEnabled::NoCollision);
	}

	double Most = 0.0;
	for (const TPair<const void*, double>& One : Fades)
	{
		Most = FMath::Max(Most, One.Value);
	}
	const bool bFaded = Most > 0.0;
	if (bFaded != bShownFaded || (bFaded && Top))
	{
		if (UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>())
		{
			for (UStaticMeshComponent* Part : { Body.Get(), Top.Get() })
			{
				if (!Part || !Part->GetStaticMesh())
				{
					continue;
				}
				for (int32 Slot = 0; Slot < Part->GetStaticMesh()->GetStaticMaterials().Num(); ++Slot)
				{
					UMaterialInterface* Plain = Part->GetStaticMesh()->GetMaterial(Slot);
					UMaterialInterface* Shown = bFaded ? City->SeeThrough(Plain) : Plain;
					if (Part->GetMaterial(Slot) != Shown)
					{
						Part->SetMaterial(Slot, Shown);
					}
				}
			}
		}
		bShownFaded = bFaded;
	}
	SetNumber(FadeNumber, Most);
	LetLightThrough(*Body, Most);
	if (Top)
	{
		LetLightThrough(*Top, Most);
	}
	SetNumber(WindowsNumber, Windows);
	SetNumber(TintNumber, Tint.R);
	SetNumber(TintNumber + 1, Tint.G);
	SetNumber(TintNumber + 2, Tint.B);
	ShowFall();
}

void ADestructibleBuilding::ShowFall()
{
	if (Hinge)
	{
		const FVector Axis = FVector::UpVector ^ FVector(Piece.Direction, 0.0);
		Hinge->SetWorldRotation(FQuat(Axis, Fall.Angle) * GetActorQuat());
	}
}

FTransform ADestructibleBuilding::GetTopTransform() const
{
	return Top ? Top->GetComponentTransform() : Body->GetComponentTransform();
}

void ADestructibleBuilding::SetNumber(int32 Slot, float Value)
{
	Body->SetCustomPrimitiveDataFloat(Slot, Value);
	if (Top)
	{
		Top->SetCustomPrimitiveDataFloat(Slot, Value);
	}
}

void ADestructibleBuilding::SetFade(const void* Viewer, double Fade)
{
	const int32 Found = Fades.IndexOfByPredicate([Viewer](const TPair<const void*, double>& One) { return One.Key == Viewer; });
	if (Found != INDEX_NONE)
	{
		Fades.RemoveAtSwap(Found);
	}
	if (Fade > 0.0)
	{
		Fades.Emplace(Viewer, Fade);
	}
	Show();
}

void ADestructibleBuilding::BreakWindows(double Share)
{
	if (Share > Windows)
	{
		Windows = Share;
		SetNumber(WindowsNumber, Windows);
	}
}

bool ADestructibleBuilding::IsDoneWith(const AActor& Who) const
{
	return Met.ContainsByPredicate([&Who](const TWeakObjectPtr<AActor>& One) { return One.Get() == &Who; });
}

bool ADestructibleBuilding::TopIsBetween(const FVector& From, const FVector& To) const
{
	if (!Top || !Top->GetStaticMesh())
	{
		return false;
	}
	const FTransform& Where = Top->GetComponentTransform();
	const FVector Start = Where.InverseTransformPosition(From);
	const FVector End = Where.InverseTransformPosition(To);
	const FBox Box = Top->GetStaticMesh()->GetBoundingBox().ExpandBy(3.0 * Kaiju::Metre);
	return Box.IsInsideOrOn(Start) || (From != To && FMath::LineBoxIntersection(Box, Start, End, End - Start));
}
