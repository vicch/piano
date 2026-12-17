\version "2.24.3"

#(define title      "Minuet")
#(define title-font "")
#(define source     "A First Book of Classical Music")
#(define total-page 1)

\include "../../template/base.ly"

\score {
  \new PianoStaff <<
    \chords {
    }
    \new Staff {
      \clef treble
      \key c \major
      \time 3/4
      \tempo "Andante grazioso"
      
      g'4^5 c'8( d'8 e'8 f'8 | g'4) c'4-. c'4-.      | a'4^3 f'8( g'8 a'8 b'8 | c''4) c'4-. c'4-. | \break
      f'4^4 g'8( f'8 e'8 d'8 | e'4^4) f'8( e'8 d'8 c'8 | b4) c'8( d'8 e'8 c'8 | e'4 d'2)          | \break
      g'4 c'8( d'8 e'8 f'8 | g'4) c'4-. c'4-.      | a'4( f'8 g'8 a'8 b'8 | c''4) c'4-. c'4-. | \break
      f'4 g'8( f'8 e'8 d'8 | e'4) f'8( e'8 d'8 c'8 | d'4) e'8( d'8 c'8 b8 | c'2.\fermata)     | \bar "|."
    }
    \new Dynamics {
      s2.\p | s2. | s2.   | s2.   |
      s2.   | s2. | s2.   | s2.   |
      s2.   | s2. | s2.   | s2.   |
      s2.   | s2. | s2.\> | s2.\! |
    }
    \new Staff {
      \clef bass
      \key c \major
      \time 3/4
      
      e2.~  | e2.      | f2.       | e2.                    |
      d2.   | c2.      | g2.~      | g4~ g8 f8 e8 d8        |
      e2 d4 | c4 e4 c4 | f2.       | e4 f8 e8 d8 c8         |
      d2.   | c2 e4    | f4 g4 g,4 | c2\fermata c,4\fermata |
    }
  >>
  \layout {}
  \midi {}
}
