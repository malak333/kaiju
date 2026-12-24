#pragma once

#include "CoreMinimal.h"
#include "Player/KaijuControls.h"

class FBatchedElements;
class FCanvas;

/** Storm grey and ember: every colour on the screen comes from here. */
namespace KaijuPaint
{
	KAIJU_API FLinearColor Hex(uint32 Rgb, float Alpha = 1.f);
	inline const FLinearColor Night = Hex(0x080B0F);
	inline const FLinearColor Slate = Hex(0x1B222A);
	inline const FLinearColor Steel = Hex(0x7F8B97);
	inline const FLinearColor Fog = Hex(0xB9C2CA);
	inline const FLinearColor Paper = Hex(0xF1EEE8);
	inline const FLinearColor Ember = Hex(0xE8692A);
	inline const FLinearColor Flame = Hex(0xFFB468);
	inline const FLinearColor Ice = Hex(0x9CC3DC);
	inline FLinearColor Fade(FLinearColor Color, float Alpha) { Color.A *= Alpha; return Color; }
}

enum class EInkFace : uint8 { Light, Regular, Bold, Condensed, Black };
enum class EInkAlign : uint8 { Left, Center, Right };

struct FInkText
{
	EInkFace Face = EInkFace::Regular;
	/** Height of the letters' line, in design units */
	float Size = 24.f;
	FLinearColor Color = KaijuPaint::Paper;
	EInkAlign Align = EInkAlign::Left;
	/** Between letters, in thousandths of the size */
	int32 Spacing = 0;
	/** 0 to 1: a soft dark edge, for text over the city */
	float Shadow = 0.f;
};

/**
 * Draws on one player's part of the screen, in design units: it is always 1080 high, whatever the real size. Edges are
 * smoothed, letters are made at their real size, and neither costs memory from frame to frame.
 */
class KAIJU_API FKaijuInk
{
public:
	/** Pixels of the part to draw on. A part taller than it is wide gets smaller units, so that everything still fits. */
	FKaijuInk(FCanvas& InCanvas, float Width, float Height);

	float GetWide() const { return Wide; }
	float GetHigh() const { return High; }
	float GetScale() const { return Scale; }

	void Box(float X, float Y, float W, float H, const FLinearColor& Color);
	/** From left to right, or from top to bottom */
	void Fade(float X, float Y, float W, float H, const FLinearColor& From, const FLinearColor& To, bool bDown = false);
	void Frame(float X, float Y, float W, float H, float Thick, const FLinearColor& Color);
	void Line(const FVector2f& From, const FVector2f& To, float Thick, const FLinearColor& Color);
	/** Any shape without dents */
	/** A patch that is thickest in the middle and has no edge anywhere, to put behind words */
	void Cloud(float X, float Y, float W, float H, const FLinearColor& Color);
	void Shape(TConstArrayView<FVector2f> Corners, const FLinearColor& Color);
	void Disc(const FVector2f& Center, float Radius, const FLinearColor& Color);
	/** Part of a ring, clockwise from the top */
	void Ring(const FVector2f& Center, float Radius, float Thick, const FLinearColor& Color, float Share = 1.f, float From = 0.f);
	void RoundBox(float X, float Y, float W, float H, float Radius, const FLinearColor& Color);

	/** Y is the line the letters stand on. Returns how wide it is. */
	float Write(FStringView Text, float X, float Y, const FInkText& Style);
	float Measure(FStringView Text, const FInkText& Style);
	/** Breaks between words. Returns the number of lines. */
	int32 WriteLines(FStringView Text, float X, float Y, float Width, float LineHeight, const FInkText& Style);

	/** The picture of a button. X is its left edge and Y its middle. Returns its width. */
	float Button(EKaijuControl Control, EKaijuDevice Device, float X, float Y, float Size, float Alpha = 1.f);
	float ButtonWidth(EKaijuControl Control, EKaijuDevice Device, float Size);

	/** Lets go of all letters, before the renderer goes away. */
	static void Forget();

private:
	FVector2f Px(float X, float Y) const { return FVector2f(X, Y) * Scale; }
	int32 Corner(const FVector2f& At, const FLinearColor& Color);
	void Quad(const FVector2f& A, const FVector2f& B, const FVector2f& C, const FVector2f& D, const FLinearColor& Ca, const FLinearColor& Cb, const FLinearColor& Cc, const FLinearColor& Cd);
	void Triangle(int32 A, int32 B, int32 C);
	/** In pixels, with a soft edge */
	void Polygon(TConstArrayView<FVector2f> Corners, const FLinearColor& Color);
	FBatchedElements& Batch();

	FCanvas& Canvas;
	float Scale = 1.f;
	float Wide = 1920.f;
	float High = 1080.f;
};
