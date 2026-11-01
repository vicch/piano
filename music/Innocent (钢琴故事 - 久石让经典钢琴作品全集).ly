\version "2.24.3"

#(define title      "Innocent")
#(define title-font "")
#(define source     "钢琴故事 - 久石让经典钢琴作品全集")
#(define total-page 3)

\include "../template/base.ly"

\score {
  \new PianoStaff \with {
    \consists "Span_arpeggio_engraver"
  } <<
    \set PianoStaff.connectArpeggios = ##t
    \chords {
    }
    \new Staff {
      \tempo 4 = 96
      \clef treble
      \key f \major
      \time 4/4
      
      <g''' d''' c'''>4.\arpeggio d'''8 d'''2~ | d'''1 | <f''' c''' bf''>4.\arpeggio c'''8 c'''2~      | c'''1         | \break
      <ef''' bf'' f''>1\arpeggio               | f'''1 | <d''' a'' g''>1\arpeggio                      | r2. d''8 e''8 | \break

      f''4. e''8 f''4 a''4 | e''2. a'4 | d''4.       c''8 d''4 f''4 | c''2. a'4       | \break
      bf'4. a'8 bf'4  f''4 | a'2. f''4 | <e'' gs'>4. b'8  b'4  e''4 | e''2. d''8 e''8 | \break
      f''4. e''8 f''4 a''4 | e''2. a'4 | d''4.       c''8 d''4 f''4 | c''2. a'4       | \break
      
      bf'4 f''8 e''4. f''4 | g''4 a''8 f''8 f''2 | <f'' bf'>8 e''8 d''4 <e'' g'>4 <cs'' as'>4 | <d'' a' f'>2. f''8 g''8 | a''4. g''8 a''4 c'''4 | \break
      g''2. g''8 c''8 | f''4. e''8 f''4 a''4 | a''1 | d''8 e''8 f''4 e''8 f''8 g''4 | \break
      f''4. c''8 c''2 | <bf'' f'' d''>4 a''4 g''4 f''4 | \break
      a''1 | cs'2. a''4 | d'''2 c'''2 | a''4 g''8 f''8 f''2 | \break
      g''4 f''8 g''8 g''4 c'''4 | a''2. a''4 | d'''2 c'''2 | <a'' d'' a'>4 g''8 f''8 f''2 | \break
      g''4 f''8 g''8 g''4 e''4 | d''2. d''8 e''8 | \break
      f''4. e''8 f''4 a''4 | e''2. e''8 a'8 | d''4. c''8 d''4 f''4 | c''2. r8 a'8 | \break
      bf'4. a'8 bf'4 f''4 | a'2. f''4 | e''4. b'8 b'4 e''4 | e''2. d''8 e''8 | \break
      f''4. e''8 f''4 a''4 | e''2. e''8 a'8 | \break
      d''4. c''8 d''4 f''4 | c''2. a'4 | bf'4 f''8 e''4. f''4 | g''4 a''8 f''8 f''4 | \break
      f''8 e''8 d''4 e''4 cs''4 | d''2. d'8 e'8 | f'4. e'8 f'4 a'4 | e'2 r8 a8 bf8 c'8 | \break
      d'2 | d''8 a''8 g''8 a''8 d'''8 a''8 g''8 a''8 | \break
      d''8 a''8 g''8 a''8 d'''8 a''8 g''8 a''8 | d''1 | \break \bar "|."
    }
    \new Staff {
      \clef treble
      \key f \major
      \time 4/4
      
      <d'' bf' ef'>4.\arpeggio r8 r2 | r1 | <c'' a' d'>4.\arpeggio r8 r2 | r1 |
      <c'' g' d'>1\arpeggio          | r1 | <a' e' a>1\arpeggio          | r1 |
      
      \clef bass
      <f' e' d'>1 | <e' f' c'>1 | <f' d' bf>1 | <g' f' a>1 | 
      <d' bf g>1  | <d' a f>1   |<d' e>1      | a1         | 
      <f' e' d'>1 | <f' e' c'>1 | <f' d' bf>1 | <g' f' a>1 |
      
      <d' bf g>1  |
      
      d4 a4 d'2 | g2 a2 | d4 a4 d'2 | f4 c'4 f'4 c'4 |
      e4 c'4 g'4 c'4 | d4 a4 f'4 a4 | c4 a4 e'4 a4 | bf,4 f4 bf,4 g4 |
      a,4 f4 c'4 f4 | g,4 d4 bf4 d4 |
      a,4 e8 a8 d'8 e'8 a'8 e'8 | a,4 e4 a4 a,4 | d8 a8 f'8 a8 e'8 a8 d'8 a8 | bf,4 f8 d'8 d'8 f8 d'8 f8 |
      c8 g8 c'8 e'8 e'8 c'8 g4 | f,8 c8 a8 c8 c8 c8 a8 <e e,>8 | d,8 a,8 d8 f8 a8 f8 d'8 f8 | bf,4 f8 d'8 d'8 f8 d'8 f8 |
      c8 g8 c'8 e'8 e'8 c'8 g4 | d4 a4 d'2 |
      d4 a4 f'4 a4 | c4 a4 e'4 a4 | bf,4 f4 bf4 f4 | a,4 f4 c'4 f4 |
      g,4 d4 bf4 d4 | f,4 f4 a4 d'4 | e,8 b,8 e8 gs8 gs8 e'8 bf8 | a,8 c8 a8 cs'8 g8 e'8 bf8 |
      d8 a8 f'8 a8 e'8 a8 d'8 a8 | c8 a8 e'8 a8 d'8 a8 c'8 a8 |
      bf,8 f8 d'8 f8 c'8 f8 bf8 f8 | c8 f8 c'8 f8 a8 f8 bf8 f8 | c8 f8 c'8 f8 a8 f8 c'8 f8 | g,8 d8 bf8 d8 a8 d8 g8 d8 |
      d,8 a,8 e8 f8 c'2 | <d' g>2 a2 | d4 a4 d'2 | <a d>2 g2 |
      <a d>2 | <a c>1 |
      <a f bf,>2 | <a f bf,>1 | <a f bf,>1 | \bar "|."
    }
  >>
  \layout {}
  \midi {}
}
