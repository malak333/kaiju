#pragma once

#include "GameFramework/HUD.h"
#include "KaijuHUD.generated.h"

/** Speed, gear and mass while the weight is being tuned. */
UCLASS()
class KAIJU_API AKaijuHUD : public AHUD
{
	GENERATED_BODY()

public:
	virtual void BeginPlay() override;
	virtual void DrawHUD() override;

private:
	void Write(const FString& Text, float X, float Y);

	/** The last blow, in words */
	FString LastHit;
};
