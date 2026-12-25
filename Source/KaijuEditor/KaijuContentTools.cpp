#include "KaijuContentTools.h"
#include "AssetRegistry/AssetRegistryModule.h"
#include "Engine/StaticMesh.h"
#include "FractureEngineFracturing.h"
#include "GeometryCollection/GeometryCollection.h"
#include "GeometryCollection/GeometryCollectionClusteringUtility.h"
#include "GeometryCollection/GeometryCollectionConvexUtility.h"
#include "GeometryCollection/GeometryCollectionEngineConversion.h"
#include "GeometryCollection/GeometryCollectionObject.h"
#include "IMeshReductionInterfaces.h"
#include "IMeshReductionManagerModule.h"
#include "Materials/MaterialInterface.h"
#include "MeshDescription.h"
#include "OverlappingCorners.h"
#include "PhysicsEngine/BodySetup.h"
#include "StaticMeshAttributes.h"
#include "StaticMeshOperations.h"

namespace
{
	/** Pieces fly in dust, and are small: they need far fewer triangles than the building they come from. */
	constexpr int32 MostDebrisTriangles = 50000;

	FMeshDescription Simplified(const FMeshDescription& Mesh)
	{
		const int32 Triangles = Mesh.Triangles().Num();
		IMeshReduction* Reducer = FModuleManager::LoadModuleChecked<IMeshReductionManagerModule>("MeshReductionInterface").GetStaticMeshReductionInterface();
		if (!Reducer || Triangles <= MostDebrisTriangles)
		{
			return Mesh;
		}
		FOverlappingCorners Corners;
		FStaticMeshOperations::FindOverlappingCorners(Corners, Mesh, 0.01f);
		FMeshReductionSettings Settings;
		Settings.PercentTriangles = (float)MostDebrisTriangles / Triangles;
		Settings.bRecalculateNormals = true;
		float Off = 0.f;
		FMeshDescription Out;
		FStaticMeshAttributes(Out).Register();
		Reducer->ReduceMeshDescription(Out, Off, Mesh, Corners, Settings);
		return Out;
	}
}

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
	// It has to be there the moment the building comes apart: this much of it is always loaded.
	Asset->NaniteMinimumResidencyInKB = 4096;
	Asset->Materials.Append(Materials);
	const int32 InsideIndex = Asset->Materials.Add(Inside);
	const FMeshDescription* Full = FGeometryCollectionEngineConversion::GetMaxResMeshDescriptionWithNormalsAndTangents(Mesh);
	if (!Full)
	{
		return nullptr;
	}
	const FMeshDescription Light = Simplified(*Full);
	FGeometryCollectionEngineConversion::AppendMeshDescription(&Light, Mesh->GetName(), 0, FTransform::Identity, Asset->GetGeometryCollection().Get(), nullptr, false, false);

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
		70.f, 0.002f, 0.5f, 2.f, 2, 500.f, false, 50.f);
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
	// Without a hull of its own a piece gets no body and hangs in the air with the rest.
	FGeometryCollectionConvexUtility::GenerateLeafConvexHulls(Collection, false, {}, FGeometryCollectionConvexUtility::FLeafConvexHullSettings(30.0, EGenerateConvexMethod::ComputedFromGeometry));
	for (FGeometryCollectionSizeSpecificData& Size : Asset->SizeSpecificData)
	{
		for (FGeometryCollectionCollisionTypeData& Shape : Size.CollisionShapes)
		{
			// Neighbours overlap a little; a bit smaller and they fall apart instead of bursting.
			Shape.CollisionObjectReductionPercentage = 12.f;
		}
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

void UKaijuContentTools::SetMaterials(UStaticMesh* Mesh, const TArray<UMaterialInterface*>& Materials)
{
	TArray<FStaticMaterial>& Slots = Mesh->GetStaticMaterials();
	for (int32 I = 0; I < Slots.Num() && I < Materials.Num(); ++I)
	{
		Slots[I].MaterialInterface = Materials[I];
	}
	Mesh->MarkPackageDirty();
}
