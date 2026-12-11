\version "2.24.3"
\language "english"

\include "./helpers.ly"

% Global staff size setting (20pt)
#(set-global-staff-size 20)

% ==============================================================================
% HEADER DEFAULTS
% ==============================================================================

\header {
  % Automatically pulls global 'source' variable if defined
  tagline = #(if (defined? 'source) source #f)
}

% ==============================================================================
% PAPER & PAGE LAYOUT
% ==============================================================================

\paper {
  #(set-paper-size "letter")

  top-margin    = #16
  bottom-margin = #16
  left-margin   = #16
  right-margin  = #16

  % Gap between two consecutive systems (staff rows)
  system-system-spacing.basic-distance = #16
  system-system-spacing.minimum-distance = #8
  system-system-spacing.padding = #4

  % Gap between the top of the printable area and the first markup
  % (the title)
  top-markup-spacing.basic-distance = #8
  top-markup-spacing.minimum-distance = #4
  top-markup-spacing.padding = #2

  % Gap between two stacked markups, e.g. title above composer
  markup-markup-spacing.basic-distance = #8
  markup-markup-spacing.minimum-distance = #4
  markup-markup-spacing.padding = #2

  % Gap between the last markup above and the first system below it,
  % e.g. composer line above the first staff row.
  markup-system-spacing.basic-distance = #8
  markup-system-spacing.minimum-distance = #4
  markup-system-spacing.padding = #2

  % Gap between the last system on a page and the bottom margin
  last-bottom-spacing.basic-distance = #16
  last-bottom-spacing.minimum-distance = #8
  last-bottom-spacing.padding = #4

  indent = #0

  scoreTitleMarkup = \markup \fill-line {
    \null "Engraved by vicch"
  }

  bookTitleMarkup = \markup {
    \override #'(baseline-skip . 3)
    \column {
      \fill-line {
        \null
        \format-title % Renders the title with your size & font overrides
        \null
      }
      \vspace #2.0
      \fill-line {
        \fromproperty #'header:poet
        \fromproperty #'header:composer
      }
    }
  }

  print-page-number = ##t
  oddHeaderMarkup  = \markup \null
  evenHeaderMarkup = \oddHeaderMarkup

  oddFooterMarkup = \markup {
    \fill-line {
      \null
      \null
      \concat {
        \fromproperty #'page:page-number-string
        "/"
        #total-page-markup
      }
    }
  }
  evenFooterMarkup = \oddFooterMarkup
}


% ==============================================================================
% GLOBAL SCORE LAYOUT & CONTEXT OVERRIDES
% ==============================================================================

\layout {
  \context {
    \Score
    barNumberVisibility = #first-bar-number-invisible-save-broken-bars
    %barNumberVisibility = #all-bar-numbers-visible

    \override StaffGrouper.staff-staff-spacing.basic-distance = #9
    \override StaffGrouper.staff-staff-spacing.padding = #3

    \override TimeSignature.style = #'numbered
    \override TimeSignature.break-visibility = #end-of-line-invisible
    \override SectionLabel.font-size = #-2

    \override Stem.length-fraction = #1
    \override Stem.thickness = #1.5
    \override Beam.damping = #1.2

    \override Slur.ratio = #0.4      % curve height / curve length (default about 0.33)
    \override Slur.height-limit = #3 % cap on height, in staff-spaces (default about 2)
    \override Slur.eccentricity = #0 % 0 = symmetric arch; positive shifts the peak right
    \override Slur.control-points = #stitched-slur-points

    \override Tie.details.ratio = #0.4
    \override Tie.details.height-limit = #1.5
  }

  \context {
    \Staff
    ottavationMarkups = #ottavation-ordinals
    explicitKeySignatureVisibility = #end-of-line-invisible
  }

  \context {
    \Voice
    \override Fingering.font-encoding = #'latin1
    \override Fingering.font-family = #'sans
    \override Fingering.font-size = #-4
    \override Fingering.font-series = #'medium

    % Position closely above individual noteheads
    \override Fingering.add-stem-support = ##t
    \override Fingering.skyline-horizontal-threshold = #0.1
    \override Fingering.staff-padding = #'()
  }

  \context {
    \ChordNames
    \override ChordName.font-family = #'roman
    \override ChordName.font-size = #-2
    noChordSymbol = #""
  }
}


% ==============================================================================
% MIDI EXPORT SETTINGS
% ==============================================================================

\midi {
  \context {
    \ChordNames
    \remove "Note_performer"
  }
}


% ==============================================================================
% REUSABLE SHORTCUTS & MACROS
% ==============================================================================

A = \sectionLabel \markup { \box "A" }
B = \sectionLabel \markup { \box "B" }
C = \sectionLabel \markup { \box "C" }
D = \sectionLabel \markup { \box "D" }
E = \sectionLabel \markup { \box "E" }

callout = _\markup { \arrow-head #Y #UP ##t }
