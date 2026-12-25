#include "Match/TestCity.h"
#include "AssetRegistry/AssetRegistryModule.h"
#include "City/BuildingData.h"
#include "City/DestructibleBuilding.h"
#include "KaijuUnits.h"

namespace
{
	/** Metres: a block, an avenue along Y and a street along X */
	const FVector2D Block(140.0, 80.0);
	constexpr double Avenue = 40.0;
	constexpr double Street = 30.0;
	constexpr double Gap = 2.0;
}

TArray<UBuildingData*> KaijuTestCity::FindTypes()
{
	TArray<UBuildingData*> Types;
	TArray<FAssetData> Found;
	IAssetRegistry& Registry = FModuleManager::LoadModuleChecked<FAssetRegistryModule>("AssetRegistry").Get();
	Registry.ScanPathsSynchronous({ TEXT("/Game/City/Buildings") });
	Registry.GetAssetsByClass(UBuildingData::StaticClass()->GetClassPathName(), Found);
	Found.Sort([](const FAssetData& A, const FAssetData& B) { return A.AssetName.LexicalLess(B.AssetName); });
	for (const FAssetData& One : Found)
	{
		if (UBuildingData* Data = Cast<UBuildingData>(One.GetAsset()))
		{
			Types.Add(Data);
		}
	}
	if (Types.IsEmpty())
	{
		Types = { UBuildingData::MakeBlock(EBuildingClass::Weak, FVector2D(42, 34), 27, 6), UBuildingData::MakeBlock(EBuildingClass::Weak, FVector2D(30, 36), 22, 5),
			UBuildingData::MakeBlock(EBuildingClass::Medium, FVector2D(40, 36), 60, 12), UBuildingData::MakeBlock(EBuildingClass::Medium, FVector2D(44, 34), 75, 14) };
	}
	return Types;
}

int32 KaijuTestCity::Build(UWorld& World, const TArray<UBuildingData*>& Types, int32 BlocksX, int32 BlocksY, int32 Seed)
{
	FRandomStream Random(Seed);
	int32 Count = 0;
	for (int32 Bx = 0; Bx < BlocksX; ++Bx)
	{
		for (int32 By = 0; By < BlocksY; ++By)
		{
			const FVector2D Middle((Bx - (BlocksX - 1) * 0.5) * (Block.X + Avenue), (By - (BlocksY - 1) * 0.5) * (Block.Y + Street));
			for (const double Row : { -1.0, 1.0 })
			{
				// As many as fit beside each other, with a hole here and there.
				double X = -Block.X * 0.5;
				for (int32 Tries = 0; Tries < 12; ++Tries)
				{
					UBuildingData* Data = Types[Random.RandHelper(Types.Num())];
					if (Data->Size.Y > Block.Y * 0.5 || X + Data->Size.X > Block.X * 0.5 || Random.FRand() < 0.15f)
					{
						continue;
					}
					const FVector2D At = Middle + FVector2D(X + Data->Size.X * 0.5, Row * (Block.Y * 0.5 - Data->Size.Y * 0.5));
					Count += ADestructibleBuilding::Spawn(World, *Data, FVector(At, 0.0) * Kaiju::Metre, Row < 0.0 ? 0.0 : 180.0) ? 1 : 0;
					X += Data->Size.X + Gap;
				}
			}
		}
	}
	return Count;
}
