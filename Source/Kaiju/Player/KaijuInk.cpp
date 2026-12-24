#include "Player/KaijuInk.h"
#include "BatchedElements.h"
#include "CanvasItem.h"
#include "CanvasTypes.h"
#include "EngineFontServices.h"
#include "Fonts/FontCache.h"
#include "RenderUtils.h"
#include "Styling/CoreStyle.h"

namespace
{
	/** A split screen is narrower than this in design units, or things would not fit beside each other. */
	constexpr float Narrowest = 1180.f;
	constexpr int32 MostWords = 500;

	struct FWord
	{
		FShapedGlyphSequencePtr Shape;
		float Width = 0.f;
		uint64 Used = 0;
	};
	TMap<uint32, FWord>& Words()
	{
		static TMap<uint32, FWord> All;
		return All;
	}

	const FName& FaceName(EInkFace Face)
	{
		static const FName Names[] = { TEXT("Light"), TEXT("Regular"), TEXT("Bold"), TEXT("BoldCondensed"), TEXT("Black") };
		return Names[(int32)Face];
	}

	const FWord* WordFor(FStringView Text, const FInkText& Style, float Scale)
	{
		if (Text.IsEmpty() || !FEngineFontServices::IsInitialized())
		{
			return nullptr;
		}
		const int32 Pixels = FMath::Max(6, FMath::RoundToInt(Style.Size * Scale));
		const uint32 Key = HashCombineFast(HashCombineFast(GetTypeHash(Text), Pixels * 8 + (int32)Style.Face), Style.Spacing);
		TMap<uint32, FWord>& All = Words();
		FWord* Known = All.Find(Key);
		if (!Known || !Known->Shape || Known->Shape->IsDirty())
		{
			const TSharedPtr<FSlateFontCache> Cache = FEngineFontServices::Get().GetFontCache();
			if (!Cache)
			{
				return nullptr;
			}
			if (All.Num() > MostWords)
			{
				for (auto It = All.CreateIterator(); It; ++It)
				{
					if (It->Value.Used + 120 < GFrameCounter)
					{
						It.RemoveCurrent();
					}
				}
			}
			// Slate counts in points: 72 to an inch of 96 pixels.
			FSlateFontInfo Font = FCoreStyle::GetDefaultFontStyle(FaceName(Style.Face), Pixels * 0.75f);
			Font.LetterSpacing = Style.Spacing;
			FWord Word;
			Word.Shape = Cache->ShapeBidirectionalText(Text.GetData(), 0, Text.Len(), Font, 1.f, TextBiDi::ETextDirection::LeftToRight, ETextShapingMethod::KerningOnly);
			// The last letter has its space too, but nothing after it.
			Word.Width = Word.Shape->GetMeasuredWidth() - Style.Spacing * 0.001f * Pixels;
			Known = &All.Add(Key, MoveTemp(Word));
		}
		Known->Used = GFrameCounter;
		return Known;
	}
}

FLinearColor KaijuPaint::Hex(uint32 Rgb, float Alpha)
{
	FLinearColor Out = FLinearColor::FromSRGBColor(FColor((Rgb >> 16) & 255, (Rgb >> 8) & 255, Rgb & 255));
	Out.A = Alpha;
	return Out;
}

FKaijuInk::FKaijuInk(FCanvas& InCanvas, float Width, float Height)
	: Canvas(InCanvas)
{
	Scale = FMath::Max(0.1f, FMath::Min(Height / 1080.f, Width / Narrowest));
	Wide = Width / Scale;
	High = Height / Scale;
}

void FKaijuInk::Forget()
{
	Words().Empty();
}

FBatchedElements& FKaijuInk::Batch()
{
	return *Canvas.GetBatchedElements(FCanvas::ET_Triangle, nullptr, GWhiteTexture, SE_BLEND_Translucent);
}

int32 FKaijuInk::Corner(const FVector2f& At, const FLinearColor& Color)
{
	return Batch().AddVertexf(FVector4f(At.X, At.Y, 0.f, 1.f), FVector2f::ZeroVector, Color, Canvas.GetHitProxyId());
}

void FKaijuInk::Triangle(int32 A, int32 B, int32 C)
{
	Batch().AddTriangle(A, B, C, GWhiteTexture, SE_BLEND_Translucent);
}

void FKaijuInk::Quad(const FVector2f& A, const FVector2f& B, const FVector2f& C, const FVector2f& D, const FLinearColor& Ca, const FLinearColor& Cb, const FLinearColor& Cc, const FLinearColor& Cd)
{
	const int32 Va = Corner(A, Ca), Vb = Corner(B, Cb), Vc = Corner(C, Cc), Vd = Corner(D, Cd);
	Triangle(Va, Vb, Vc);
	Triangle(Va, Vc, Vd);
}

void FKaijuInk::Box(float X, float Y, float W, float H, const FLinearColor& Color)
{
	Fade(X, Y, W, H, Color, Color);
}

void FKaijuInk::Fade(float X, float Y, float W, float H, const FLinearColor& From, const FLinearColor& To, bool bDown)
{
	if (W <= 0.f || H <= 0.f)
	{
		return;
	}
	// On whole pixels, so thin lines stay sharp and never vanish.
	const FVector2f A(FMath::RoundToFloat(X * Scale), FMath::RoundToFloat(Y * Scale));
	const FVector2f D(FMath::Max(A.X + 1.f, FMath::RoundToFloat((X + W) * Scale)), FMath::Max(A.Y + 1.f, FMath::RoundToFloat((Y + H) * Scale)));
	Quad(A, FVector2f(D.X, A.Y), D, FVector2f(A.X, D.Y), From, bDown ? From : To, To, bDown ? To : From);
}

void FKaijuInk::Frame(float X, float Y, float W, float H, float Thick, const FLinearColor& Color)
{
	Box(X, Y, W, Thick, Color);
	Box(X, Y + H - Thick, W, Thick, Color);
	Box(X, Y + Thick, Thick, H - Thick * 2.f, Color);
	Box(X + W - Thick, Y + Thick, Thick, H - Thick * 2.f, Color);
}

void FKaijuInk::Polygon(TConstArrayView<FVector2f> Corners, const FLinearColor& Color)
{
	const int32 Num = Corners.Num();
	if (Num < 3)
	{
		return;
	}
	float Area = 0.f;
	for (int32 I = 0; I < Num; ++I)
	{
		Area += Corners[I] ^ Corners[(I + 1) % Num];
	}
	const float Side = Area >= 0.f ? 1.f : -1.f;
	const FLinearColor Clear(Color.R, Color.G, Color.B, 0.f);
	const auto Outward = [&](int32 I)
	{
		const FVector2f Edge = Corners[(I + 1) % Num] - Corners[I % Num];
		return FVector2f(Edge.Y, -Edge.X).GetSafeNormal() * Side;
	};
	// Half a pixel in, half a pixel out: that is the soft edge.
	TArray<int32, TInlineAllocator<96>> In, Out;
	for (int32 I = 0; I < Num; ++I)
	{
		const FVector2f Before = Outward((I + Num - 1) % Num), After = Outward(I);
		FVector2f Way = (Before + After).GetSafeNormal();
		Way *= 0.5f / FMath::Max(0.35f, Way | After);
		In.Add(Corner(Corners[I] - Way, Color));
		Out.Add(Corner(Corners[I] + Way, Clear));
	}
	for (int32 I = 1; I + 1 < Num; ++I)
	{
		Triangle(In[0], In[I], In[I + 1]);
	}
	for (int32 I = 0; I < Num; ++I)
	{
		const int32 Next = (I + 1) % Num;
		Triangle(In[I], Out[I], Out[Next]);
		Triangle(In[I], Out[Next], In[Next]);
	}
}

void FKaijuInk::Cloud(float X, float Y, float W, float H, const FLinearColor& Color)
{
	constexpr int32 Across = 16;
	constexpr int32 Down = 10;
	const auto Place = [&](int32 I, int32 J) { return Px(X + W * I / Across, Y + H * J / Down); };
	const auto Thick = [&](int32 I, int32 J)
	{
		// Round, not square: corners would show as a box.
		const float U = FMath::Abs(2.f * I / Across - 1.f), V = FMath::Abs(2.f * J / Down - 1.f);
		return KaijuPaint::Fade(Color, 1.f - FMath::SmoothStep(0.25f, 1.f, FMath::Sqrt(U * U + V * V)));
	};
	for (int32 I = 0; I < Across; ++I)
	{
		for (int32 J = 0; J < Down; ++J)
		{
			Quad(Place(I, J), Place(I + 1, J), Place(I + 1, J + 1), Place(I, J + 1), Thick(I, J), Thick(I + 1, J), Thick(I + 1, J + 1), Thick(I, J + 1));
		}
	}
}

void FKaijuInk::Shape(TConstArrayView<FVector2f> Corners, const FLinearColor& Color)
{
	TArray<FVector2f, TInlineAllocator<32>> Pixels;
	for (const FVector2f& One : Corners)
	{
		Pixels.Add(One * Scale);
	}
	Polygon(Pixels, Color);
}

void FKaijuInk::Line(const FVector2f& From, const FVector2f& To, float Thick, const FLinearColor& Color)
{
	const FVector2f A = From * Scale, B = To * Scale;
	const FVector2f Along = (B - A).GetSafeNormal();
	const FVector2f Side = FVector2f(-Along.Y, Along.X) * FMath::Max(1.f, Thick * Scale) * 0.5f;
	const FVector2f Corners[] = { A - Side, B - Side, B + Side, A + Side };
	Polygon(Corners, Color);
}

void FKaijuInk::Disc(const FVector2f& Center, float Radius, const FLinearColor& Color)
{
	const int32 Num = FMath::Clamp(FMath::RoundToInt(Radius * Scale * 1.2f), 12, 64);
	TArray<FVector2f, TInlineAllocator<64>> Corners;
	for (int32 I = 0; I < Num; ++I)
	{
		float S, C;
		FMath::SinCos(&S, &C, UE_TWO_PI * I / Num);
		Corners.Add((Center + FVector2f(C, S) * Radius) * Scale);
	}
	Polygon(Corners, Color);
}

void FKaijuInk::Ring(const FVector2f& Center, float Radius, float Thick, const FLinearColor& Color, float Share, float From)
{
	Share = FMath::Clamp(Share, 0.f, 1.f);
	if (Share <= 0.f)
	{
		return;
	}
	const int32 Num = FMath::Max(2, FMath::CeilToInt(FMath::Clamp(Radius * Scale * 1.4f, 16.f, 90.f) * Share));
	const float Middle = Radius * Scale;
	const float Half = FMath::Max(0.75f, Thick * Scale * 0.5f);
	const FLinearColor Clear(Color.R, Color.G, Color.B, 0.f);
	const float Radii[] = { Middle - Half - 0.5f, Middle - Half + 0.5f, Middle + Half - 0.5f, Middle + Half + 0.5f };
	int32 Last[4] = {};
	for (int32 I = 0; I <= Num; ++I)
	{
		float S, C;
		FMath::SinCos(&S, &C, UE_TWO_PI * (From + Share * I / Num));
		int32 Now[4];
		for (int32 R = 0; R < 4; ++R)
		{
			Now[R] = Corner(Center * Scale + FVector2f(S, -C) * Radii[R], R == 0 || R == 3 ? Clear : Color);
		}
		for (int32 R = 0; R < 3 && I > 0; ++R)
		{
			Triangle(Last[R], Last[R + 1], Now[R + 1]);
			Triangle(Last[R], Now[R + 1], Now[R]);
		}
		FMemory::Memcpy(Last, Now, sizeof(Now));
	}
}

void FKaijuInk::RoundBox(float X, float Y, float W, float H, float Radius, const FLinearColor& Color)
{
	Radius = FMath::Min3(Radius, W * 0.5f, H * 0.5f);
	TArray<FVector2f, TInlineAllocator<32>> Corners;
	const FVector2f Middles[] = { { X + W - Radius, Y + Radius }, { X + W - Radius, Y + H - Radius }, { X + Radius, Y + H - Radius }, { X + Radius, Y + Radius } };
	for (int32 Q = 0; Q < 4; ++Q)
	{
		for (int32 I = 0; I <= 5; ++I)
		{
			float S, C;
			FMath::SinCos(&S, &C, UE_HALF_PI * (Q - 1 + I / 5.f));
			Corners.Add((Middles[Q] + FVector2f(C, S) * Radius) * Scale);
		}
	}
	Polygon(Corners, Color);
}

float FKaijuInk::Measure(FStringView Text, const FInkText& Style)
{
	const FWord* Word = WordFor(Text, Style, Scale);
	return Word ? Word->Width / Scale : 0.f;
}

float FKaijuInk::Write(FStringView Text, float X, float Y, const FInkText& Style)
{
	const FWord* Word = WordFor(Text, Style, Scale);
	if (!Word || Style.Color.A <= 0.004f)
	{
		return Word ? Word->Width / Scale : 0.f;
	}
	const float Left = X * Scale - (Style.Align == EInkAlign::Center ? Word->Width * 0.5f : Style.Align == EInkAlign::Right ? Word->Width : 0.f);
	const float Top = Y * Scale - (Word->Shape->GetMaxTextHeight() + Word->Shape->GetTextBaseline());
	const FVector2D At(FMath::RoundToFloat(Left), FMath::RoundToFloat(Top));
	const FShapedGlyphSequenceRef Shape = Word->Shape.ToSharedRef();
	const auto Print = [&](const FVector2D& Shift, const FLinearColor& Color)
	{
		FCanvasShapedTextItem Item(At + Shift, Shape, Color);
		Item.Draw(&Canvas);
	};
	if (Style.Shadow > 0.f)
	{
		const float Far = FMath::Max(1.f, Style.Size * Scale * 0.03f);
		const FLinearColor Dark = KaijuPaint::Fade(KaijuPaint::Night, Style.Shadow * Style.Color.A * 0.16f);
		for (const FVector2D& Way : { FVector2D(-1.5, 0.5), FVector2D(1.5, 0.5), FVector2D(0, -1), FVector2D(0, 2), FVector2D(-1, 2.2), FVector2D(1, 2.2), FVector2D(0, 3.2) })
		{
			Print(Way * Far, Dark);
		}
	}
	Print(FVector2D::ZeroVector, Style.Color);
	return Word->Width / Scale;
}

int32 FKaijuInk::WriteLines(FStringView Text, float X, float Y, float Width, float LineHeight, const FInkText& Style)
{
	int32 Lines = 0;
	while (!Text.IsEmpty())
	{
		int32 Fits = Text.Len();
		while (Fits > 0 && Measure(Text.Left(Fits), Style) > Width)
		{
			int32 Space = INDEX_NONE;
			Text.Left(Fits).FindLastChar(TEXT(' '), Space);
			if (Space <= 0)
			{
				break;
			}
			Fits = Space;
		}
		Write(Text.Left(Fits), X, Y + Lines * LineHeight, Style);
		Text.RightChopInline(Fits);
		Text.TrimStartInline();
		++Lines;
	}
	return Lines;
}

float FKaijuInk::ButtonWidth(EKaijuControl Control, EKaijuDevice Device, float Size)
{
	const FString Name = KaijuControls::NameOf(Control, Device);
	const bool bRound = Device != EKaijuDevice::Keyboard && (Control == EKaijuControl::Accept || Control == EKaijuControl::Back || Name.Len() == 1 || (Device == EKaijuDevice::PlayStation && Name.Len() > 2 && Name != TEXT("Options")));
	FInkText Style;
	Style.Face = EInkFace::Bold;
	Style.Size = Size * 0.5f;
	return bRound ? Size : FMath::Max(Size, Measure(Name, Style) + Size * 0.5f);
}

float FKaijuInk::Button(EKaijuControl Control, EKaijuDevice Device, float X, float Y, float Size, float Alpha)
{
	using namespace KaijuPaint;
	const TCHAR* Name = KaijuControls::NameOf(Control, Device);
	const float Width = ButtonWidth(Control, Device, Size);
	const float Half = Size * 0.5f;
	const FVector2f Middle(X + Width * 0.5f, Y);
	const FLinearColor Dark = KaijuPaint::Fade(Night, 0.72f * Alpha), Edge = KaijuPaint::Fade(Fog, 0.75f * Alpha), Bright = KaijuPaint::Fade(Paper, Alpha);
	FInkText Style;
	Style.Face = EInkFace::Bold;
	Style.Size = Size * 0.5f;
	Style.Color = Bright;
	Style.Align = EInkAlign::Center;

	const bool bStick = Device != EKaijuDevice::Keyboard && (Control == EKaijuControl::Move || Control == EKaijuControl::Look);
	const bool bRound = Device != EKaijuDevice::Keyboard && Width <= Size * 1.01f && FCString::Strlen(Name) != 2;
	if (!bRound)
	{
		const float Tall = Size * 0.84f;
		RoundBox(X, Y - Tall * 0.5f, Width, Tall, Size * 0.2f, Edge);
		RoundBox(X + 1.5f, Y - Tall * 0.5f + 1.5f, Width - 3.f, Tall - 3.f, Size * 0.17f, KaijuPaint::Fade(Slate, Alpha));
		Write(Name, Middle.X, Y + Size * 0.18f, Style);
		return Width;
	}

	Disc(Middle, Half, Dark);
	Ring(Middle, Half - 1.f, bStick ? 2.5f : 1.6f, Edge);
	const float R = Size * 0.23f, Thick = FMath::Max(1.6f, Size * 0.07f);
	const FStringView Word(Name);
	if (Word == TEXT("Circle"))
	{
		Ring(Middle, R, Thick, Bright);
	}
	else if (Word == TEXT("Cross"))
	{
		Line(Middle + FVector2f(-R, -R) * 0.85f, Middle + FVector2f(R, R) * 0.85f, Thick, Bright);
		Line(Middle + FVector2f(R, -R) * 0.85f, Middle + FVector2f(-R, R) * 0.85f, Thick, Bright);
	}
	else if (Word == TEXT("Square"))
	{
		const float S = R * 0.9f;
		Line(Middle + FVector2f(-S - Thick * 0.5f, -S), Middle + FVector2f(S + Thick * 0.5f, -S), Thick, Bright);
		Line(Middle + FVector2f(-S - Thick * 0.5f, S), Middle + FVector2f(S + Thick * 0.5f, S), Thick, Bright);
		Line(Middle + FVector2f(-S, -S), Middle + FVector2f(-S, S), Thick, Bright);
		Line(Middle + FVector2f(S, -S), Middle + FVector2f(S, S), Thick, Bright);
	}
	else if (Word == TEXT("Triangle"))
	{
		const FVector2f Top = Middle + FVector2f(0.f, -R * 1.1f), Left = Middle + FVector2f(-R * 1.08f, R * 0.75f), Right = Middle + FVector2f(R * 1.08f, R * 0.75f);
		Line(Top, Left, Thick, Bright);
		Line(Left, Right, Thick, Bright);
		Line(Right, Top, Thick, Bright);
	}
	else
	{
		Write(Name, Middle.X, Y + Size * 0.18f, Style);
	}
	return Width;
}
