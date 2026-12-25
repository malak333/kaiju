#pragma once

#include "Kismet/BlueprintFunctionLibrary.h"
#include "KaijuContentTools.generated.h"

class UGeometryCollection;
class UMaterialInterface;
class UStaticMesh;

/** What the Python content scripts can't do by themselves. */
UCLASS()
class UKaijuContentTools : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/** Breaks a mesh into about this many pieces and keeps them as an asset. Null if it can't. */
	UFUNCTION(BlueprintCallable, Category = "Kaiju")
	static UGeometryCollection* MakeDebris(UStaticMesh* Mesh, UMaterialInterface* Inside, const FString& Path, int32 Pieces, int32 Seed);

	/** All slots at once, without building the mesh again for each. */
	UFUNCTION(BlueprintCallable, Category = "Kaiju")
	static void SetMaterials(UStaticMesh* Mesh, const TArray<UMaterialInterface*>& Materials);

	/** Gives a mesh one box around all of it as its simple shape. */
	UFUNCTION(BlueprintCallable, Category = "Kaiju")
	static void BoxAround(UStaticMesh* Mesh);
};
