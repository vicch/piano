\version "2.24.3"

#(define title      "Split Fixture")
#(define title-font "")
#(define source     "")
#(define total-page 1)

\include "../template/base.ly"

\score {
  \new PianoStaff <<
    \chords {
    }
    \new Staff {
      \tempo 4 = 60
      \clef treble
      \key c \major
      \time 4/4
      
      c''1 | d''1 | e''1 | f''1 | \break
      g''1 | a''1 | b''1 | c'''1 | \break
      d'''1 | e'''1 | \bar "|."
    }
    \new Dynamics {
    }
    \new Staff {
      \clef bass
      \key c \major
      \time 4/4
      
      c1 | d1 | e1 | f1 |
      g1 | a1 | b1 | c'1 |
      d'1 | e'1 | \bar "|."
    }
  >>
  \layout {}
  \midi {}
}
