\version "2.24.3"

#(define title      "Brahms' Lullaby")
#(define title-font "")
#(define source     "EveryonePiano 544")
#(define total-page 1)

\include "../../template/base.ly"

\score {
  \new PianoStaff <<
    \chords {
      r4 | f2.  | f2. | as2. | f2. |
         | r2.  | r2. | r2.  | f2. |
         | as2. | f2. | c2.  | f2. |
         | as2. | f2. | r2.  | f2. |
    }
    \new Staff {
      \clef treble
      \key f \major
      \time 3/4
      
      \partial 4 a'8( a'8 | c''4.^2) a'8( a'4        | c''2) a'8( c''8       | f''4 e''4. d''8            | d''4 c''4) g'8( a'8 | \break
                          | bf'4 g'4) g'8( a'8       | bf'2) g'8( bf'8       | e''8^4 d''8 c''4 e''4      | f''2) f'8( f'8      | \break
                          | <d'' f''>2) d''8^5( bf'8 | <a' c''>2) a'8^2( f'8 | bf'4 c''4 d''4             | a'8 c''4.) f'8( f'8 | \break
                          | <d'' f''>2) d''8( bf'8   | <a' c''>2) a'8( f'8   | bf'8^4 c''16 bf'16 a'4 g'4 | f'2.)               | \bar "|."
    }
    \new Dynamics {
    }
    \new Staff {
      \clef bass
      \key f \major
      \time 3/4
      
      r4 | f8 a8 c'8 a8 c'8 a8    | f8 a8 c'8 a8 c'8 a8    | f8 bf8 d'8 bf8 d'8 bf8 | f8 a8 c'8 a8 c'8 a8 |
         | g8 bf8 c'8 bf8 c'8 bf8 | g8 bf8 c'8 bf8 c'8 bf8 | c8 g8 bf8 g8 bf8 g8    | f8 a8 c'8 a8 f4     |
         | f8 bf8 d'8 bf8 d'8 bf8 | f8 a8 c'8 a8 c'8 a8    | c8 g8 c'8 g8 c'8 g8    | f8 a8 c'8 a8 c'8 a8 |
         | f8 bf8 d'8 bf8 d'8 bf8 | f8 a8 c'8 a8 c'8 a8    | c8 g8 bf8 g8 bf8 g8    | f8 a8 c'8 a8 f4     | \bar "|."
    }
  >>
  \layout {}
  \midi {}
}
