\version "2.24.3"
\language "english"

#(define title      "Greensleeves")
#(define title-font "")
#(define source     "100 首让人安静的流行钢琴曲")
#(define total-page 1)

\include "../../template/base.ly"

\score {
  \new PianoStaff <<
    \chords {
      % A — Pickup and measures 1–16
      s4 |
      a2.:m  | s2.    | g2.    | e2.:m  |
      f2.    | d2.:m7 | e2.    | s2.    |
      a2.:m  | s2.    | g2.    | e2.:m  |
      f2.    | e2.    | a2.:m  | s2.    |

      % B — Measures 17–32
      c2.    | s2.    | g2.    | s2.    |
      f2.    | s2.    | e2.:7  | s2.    |
      c2.    | s2.    | g2.    | s2.    |
      f2.    | e2.:7  | a2.:m  | s2.    |

      % A' — Measures 33–40
      s2.    | s2.    | s2.    | g2.    |
      s2.    | f2.    | e2.    | a2.:m  |

      % B' and ending — Measures 41–49
      s2.    | c2.    | s2.    | g2.    |
      s2.    | a2.:m  | e2.    | a2.:m  |
      s2.    |
    }

    \new Staff {
      \clef treble
      \key a \minor
      \time 3/4
      \tempo "Allegretto"

      % A — Pickup and measures 1–16
      \partial 4 a'4^( |
      c''2 d''4          | e''4. f''8 e''4      | d''2 b'4           | g'4. a'8 b'4)       | \break
      c''2^( a'4         | a'4. gs'8 a'4        | b'2 gs'4           | e'2) a'4^(           | \break
      c''2 d''4          | e''4. f''8 e''4      | d''2 b'4           | g'4. a'8 b'4)       | \break
      c''4.^( b'8 a'4    | gs'4. fs'8 gs'4      | a'2 a'4            | a'2.)                | \break

      % B — Measures 17–32
      g''2.^(            | g''4. fs''8 e''4     | d''2 b'4           | g'4. a'8 b'4)       | \break
      c''2^( a'4         | a'4. gs'8 a'4        | b'2 gs'4           | e'2.)                | \break
      g''2.^(            | g''4. fs''8 e''4     | d''2 b'4           | g'4. a'8 b'4)       | \break
      c''4.^( b'8 a'4    | gs'4. fs'8 gs'4      | a'2.~              | a'2.)                | \break

      % A' — Measures 33–40
      e''2 \ottava #1 a''4^( | c'''2 d'''4         | e'''4. f'''8 e'''4 | d'''2 b''4           | \break
      g''4. a''8 b''4)       | c'''4.^( b''8 a''4  | gs''4. fs''8 gs''4 | a''2 a''4            | \break

      % B' and ending — Measures 41–49
      a''2.) \ottava #0  | g''2.^(              | g''4. fs''8 e''4   | d''2 b'4             | \break
      g'4. a'8_\markup { \italic "rit." } b'4) | c''4.^( b'8 a'4) | gs'4._( fs'8 gs'4) | a'2. | <c'' e'' a''>2.\arpeggio | \bar "|."
      
    }

    \new Dynamics {
      % A — Pickup and measures 1–16
      s4\mp |
      s4. s4.\<          | s2 s8 s8\!           | s2.                | s2.                  |
      s2.                | s2.\>                | s4 s2\!            | s2.                  |
      s4. s4.\<          | s2 s4\!              | s2.                | s2.                  |
      s2.                | s2.                  | s4 s2\<            | s4. s4.\!            |

      % B — Measures 17–32
      s2.\mf             | s2.                  | s2.                | s2.                  |
      s2.                | s2.                  | s2.                | s4. s4.\<            |
      s8 s4\! s4.        | s2.                  | s2.                | s2.                  |
      s2.                | s2.                  | s2.                | s2.                  |

      % A' — Measures 33–40
      s2 s4\p            | s4. s4.\<            | s2 s8 s8\!         | s2.                  |
      s2.                | s2.                  | s2.                | s4 s2\<              |

      % B' and ending — Measures 41–49
      s4. s4.\!          | s2.\mf               | s2.                | s2.                  |
      s2.                | s4. s4.\>            | s2.                | s2 s8 s8\!           |
      s2.                |
    }

    \new Staff {
      \clef bass
      \key a \minor
      \time 3/4
      \partial 4

      % A — Pickup and measures 1–16
      r4 |
      a4 c'4 e'4      | a4 c'4 e'4        | g4 b4 d'4       | e4 b4 e'4         |
      f4 a4 c'4       | d4 a4 c'4         | e4 gs4 b4       | e4 e,2            |
      a,4 a4 c'4      | a4 c'4 e'4        | g4 b4 d'4       | e4 b4 e'4         |
      f4 a4 c'4       | e4 gs4 b4         | a,4 e4 a4       | a,4 e8 a8 c'8 e'8 |

      % B — Measures 17–32
      c8 g8 c'8 e'8 c'8 g8 | c8 g8 c'8 e'8 c'8 g8 | g,8 d8 g8 b8 g8 d8   | g,8 d8 g8 b8 g8 d8   |
      f,8 c8 f8 a8 f8 c8   | f,8 c8 f8 a8 f8 c8   | e8 gs8 b8 d'8 b8 gs8 | e8 gs8 b8 d'8 b8 gs8 |
      c8 g!8 c'8 e'8 c'8 g8 | c8 g8 c'8 e'8 c'8 g8 | g,8 d8 g8 b8 g8 d8  | g,8 d8 g8 b8 g8 d8   |
      f,8 c8 f8 a8 f8 c8   | e8 gs8 b8 d'8 b8 gs8 | a,8 e8 a8 c'8 a8 e8  | a,8 e8 a8 c'8 e'8 a'8 |

      % A' — Measures 33–40
      R2. \clef treble | a'8^([ e''8 c''8 e''8 c''8 e''8]) | a'8^([ e''8 c''8 e''8 c''8 e''8]) | g'8^([ d''8 b'8 d''8 b'8 d''8]) |
      g'8^([ d''8 b'8 d''8 b'8 d''8]) | f'8_([ c''8 a'8 c''8 a'8 c''8]) | e'8_([ b'8 gs'8 b'8 gs'8 b'8]) | a8_([ e'8 a'8 c''8 a'8 e'8]) \clef bass |

      % B' and ending — Measures 41–49
      c'8^([ a8 e8 c8 a,8 e,8]) | c8^([ g8 c'8 e'8 c'8 g8]) | c8^([ g8 c'8 e'8 c'8 g8]) | g,8^([ d8 g8 b8 g8 d8]) |
      g,8^([ d8 g8 b8 g8 d8])   | <e a c'>2.\arpeggio        | <e gs b>2.\arpeggio       | a,8^([ e8 a8 c'8 e'8 a'8] | a2.) |
    }
  >>
  \layout {}
  \midi {}
}