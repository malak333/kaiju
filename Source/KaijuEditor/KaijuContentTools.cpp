#include "KaijuContentTools.h"
#include "AssetRegistry/AssetRegistryModule.h"
#include "Engine/StaticMesh.h"
#include "FractureEngineFracturing.h"
#include "GeometryCollection/GeometryCollection.h"
#include "GeometryCollection/GeometryCollectionClusteringUtility.h"
#include "GeometryCollection/GeometryCollectionEngineConversion.h"
#include "GeometryCollection/GeometryCollectionObject.h"
#include "Materials/MaterialInterface.h"
#include "PhysicsEngine/BodySetup.h"

UGeometryCollection* UKaijuContentTools::MakeDebris(UStaticMesh* Mesh, UMaterialInterface* Inside, const FString& Path, int32 Pieces, int32 Seed)
{
	if (!Mesh || !Inside)
	{
		return nullptr;
	}
	UPackage* Package = CreatePackage(*Path);
	Package->FullyLoad();
	const FName Name = *FPackageName::GetShortName(Path);
	UGeometryCollection* Asset = FindObject<UGeometryCollection>(Package, *Name.ToString());
	if (Asset)
	{
		Asset->Reset();
		Asset->Materials.Reset();
	}
	else
	{
		Asset = NewObject<UGeometryCollection>(Package, Name, RF_Public | RF_Standalone);
		FAssetRegistryModule::AssetCreated(Asset);
	}

	TArray<UMaterialInterface*> Materials;
	for (const FStaticMaterial& One : Mesh->GetStaticMaterials())
	{
		Materials.Add(One.MaterialInterface);
	}
	Asset->EnableNanite = true;
	FGeometryCollectionEngineConversion::AppendStaticMesh(Mesh, Materials, FTransform::Identity, Asset, false, false, false);
	const int32 InsideIndex = Asset->Materials.Add(Inside);

	// One place per layer of the height in turn, so the pieces are of a kind instead of a few huge ones and many crumbs.
	const FBox Box = Mesh->GetBoundingBox();
	FRandomStream Random(Seed);
	TArray<FVector> Sites;
	for (int32 I = 0; I < Pieces; ++I)
	{
		const FVector Share(Random.FRand(), Random.FRand(), (I + Random.FRand()) / Pieces);
		Sites.Add(Box.Min + Share * Box.GetSize());
	}
	FGeometryCollection& Collection = *Asset->GetGeometryCollection();
	FDataflowTransformSelection All;
	All.InitializeFromCollection(Collection, true);
	const int32 First = FFractureEngineFracturing::VoronoiFracture(Collection, All, Sites, FTransform::Identity, Seed, 1.f, FIslandSplitSettings(false), 0.f,
		60.f, 0.004f, 0.5f, 2.f, 3, 150.f, false, 50.f);
	if (First == INDEX_NONE)
	{
		UE_LOG(LogTemp, Error, TEXT("KAIJU could not break %s"), *Mesh->GetName());
		return nullptr;
	}
	// The cuts got the engine's idea of an inside material.
	TManagedArray<int32>& Ids = Collection.MaterialID;
	const TManagedArray<bool>& Internal = Collection.Internal;
	for (int32 Face = 0; Face < Ids.Num(); ++Face)
	{
		Ids[Face] = Internal[Face] ? InsideIndex : Ids[Face];
	}
	Collection.ReindexMaterials();
	Asset->InitializeMaterials();
	if (FGeometryCollectionClusteringUtility::ContainsMultipleRootBones(&Collection))
	{
		FGeometryCollectionClusteringUtility::ClusterAllBonesUnderNewRoot(&Collection);
	}
	// It is only ever used already broken.
	Asset->DamageThreshold = { 0.f, 0.f, 0.f };
	Asset->bUseSizeSpecificDamageThreshold = false;
	Asset->bMassAsDensity = true;
	Asset->Mass = 300.f;
	Asset->InvalidateCollection();
	Asset->CreateSimulationData();
	Asset->RebuildRenderData();
	Package->MarkPackageDirty();
	UE_LOG(LogTemp, Display, TEXT("KAIJU broke %s into %d pieces, %d triangles"), *Mesh->GetName(), Collection.NumElements(FGeometryCollection::GeometryGroup), Ids.Num());
	return Asset;
}

void UKaijuContentTools::BoxAround(UStaticMesh* Mesh)
{
	if (!Mesh)
	{
		return;
	}
	Mesh->CreateBodySetup();
	UBodySetup* Body = Mesh->GetBodySetup();
	Body->Modify();
	Body->RemoveSimpleCollision();
	const FBox Box = Mesh->GetBoundingBox();
	const FVector Size = Box.GetSize();
	FKBoxElem One(Size.X, Size.Y, Size.Z);
	One.Center = Box.GetCenter();
	Body->AggGeom.BoxElems.Add(One);
	Body->CollisionTraceFlag = CTF_UseSimpleAsComplex;
	Body->InvalidatePhysicsData();
	Body->CreatePhysicsMeshes();
	Mesh->MarkPackageDirty();
}
