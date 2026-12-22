#!/usr/local/cpanel/3rdparty/bin/perl
# WeAreBoss - WHM page. Each menu item is one page; add new ones to @menu.
use strict; use warnings;
use lib '/usr/local/cpanel';
use Whostmgr::ACLS (); use Whostmgr::HTMLInterface (); use Cpanel::Form (); use Cpanel::JSON (); use Cpanel::SafeRun::Object (); use MIME::Base64 ();
my $HOME = '/usr/local/cpanel/whostmgr/docroot/cgi/weareboss';
my %me = ( name => 'Rahul Verma', user => 'veerahulverma', github => 'https://github.com/veerahulverma' );
my @menu = ( [ ports => 'Allow Port' ], [ about => 'About' ] );
Whostmgr::ACLS::init_acls();
if ( !Whostmgr::ACLS::hasroot() ) { print "Status: 403\r\nContent-type: text/plain\r\n\r\nOnly root can open this page.\n"; exit; }
sub esc { my $t = shift // ''; $t =~ s/&/&amp;/g; $t =~ s/</&lt;/g; $t =~ s/>/&gt;/g; $t =~ s/"/&quot;/g; return $t; }
sub tool {
    my ( $file, $args, $in ) = @_;
    my $r = Cpanel::SafeRun::Object->new( program => "$HOME/$file", args => $args, stdin => $in // '', timeout => 90 );
    return ( undef, $r->stderr() || 'The command did not finish.' ) if $r->CHILD_ERROR();
    return ( Cpanel::JSON::Load( $r->stdout() ), undef );
}
sub engine { my ( $cmd, $in ) = @_; return tool( 'engine.py', [$cmd], $in ); }
sub updater { my ( $d, $e ) = tool( 'updater.py', [@_] ); return ( $d, $e || ( $d && $d->{'error'} ) ); }
my $f = Cpanel::Form::parseform(); my $post = ( $ENV{'REQUEST_METHOD'} // '' ) eq 'POST';
my $page = ( grep { $_->[0] eq ( $f->{'page'} // '' ) } @menu ) ? $f->{'page'} : $menu[0][0];
my ( $s, $err, $msg );
( $s, $err ) = engine('status') if $page eq 'ports';
if ( $s && $post ) {
    my $do = $f->{'do'} // '';
    my ( $n, $e );
    if ( $do eq 'save' ) {
        my %r;
        for my $d ( @{ $s->{'domains'} } ) { for my $p (qw(whm cpanel)) { $r{$d}{$p} = $f->{"$p:$d"} // $s->{'rules'}{$d}{$p} // 'allow'; } }
        ( $n, $e ) = engine( 'save', Cpanel::JSON::Dump( { rules => \%r } ) );
        $msg = 'Saved. The rules are working now.';
    }
    if ($e) { $err = $e; $msg = undef; } elsif ($n) { $s = $n; }
}
my $u;
if ( $page eq 'about' ) {
    my $do = $post ? $f->{'do'} // '' : '';
    if ( $do eq 'update' || $do eq 'back' ) {
        ( $u, $err ) = updater( $do eq 'update' ? ( 'update', $f->{'commit'} // '' ) : 'back' );
        # The page itself was replaced, so load the new one
        if ( !$err ) { print "Status: 303\r\nLocation: index.cgi?page=about&done=$do\r\n\r\n"; exit; }
    }
    my $e; ( $u, $e ) = updater( 'check', $do eq 'check' ? 'fresh' : () ); $err ||= $e;
    my $done = $f->{'done'} // ''; $msg = $done eq 'update' ? 'Updated.' : $done eq 'back' ? 'The earlier version is back.' : undef;
}
print "Content-type: text/html; charset=utf-8\r\n\r\n";
Whostmgr::HTMLInterface::defheader( 'WeAreBoss', '', '/cgi/weareboss/index.cgi' );
sub slurp { open( my $fh, '<:raw', "$HOME/$_[0]" ) or return ''; local $/; return scalar <$fh>; }
sub note { my ( $kind, $html ) = @_; print qq{<div class="note $kind" role="status">$html</div>}; }
print '<style>' . slurp('style.css') . '</style><div class="wab"><header class="top"><div class="brand">' . slurp('icon.svg')
   . '<h2>WeAreBoss</h2><span class="ver-no">v' . esc( slurp('VERSION') =~ s/\s+//gr ) . '</span></div><nav>'
  . join( '', map { '<a href="index.cgi?page=' . $_->[0] . '"' . ( $_->[0] eq $page ? ' class="on" aria-current="page"' : '' ) . ">$_->[1]</a>" } @menu ) . '</nav></header>';
note( 'bad', ( $page eq 'ports' ? 'Nothing was saved. ' : '' ) . esc($err) ) if $err;
note( 'ok', esc($msg) ) if $msg;

if ($s) {
    my $h = esc( $s->{'host'} );
    my @modes = ( [ allow => 'Allow' ], [ host => 'Host only' ], [ block => 'Block' ] );
    my @ports = ( [ whm => 'WHM (2087)' ], [ cpanel => 'cPanel (2083)' ] );
    print qq{<dl class="key"><div><dt>Allow</dt><dd>Opens on the domain and its subdomains.</dd></div><div><dt>Host only</dt><dd>Opens on the main domain only. Its subdomains are blocked.</dd></div><div><dt>Block</dt><dd>Blocked on the domain and its subdomains.</dd></div></dl>
<p class="hint"><b>$h</b> always stays open. Websites are not affected. If Cloudflare does not send the domain name to this server, the domain cannot be blocked here.</p>
<div class="bar"><div class="chips" role="group" aria-label="Show domains"><button type="button" class="chip" value="all">All <b></b></button><button type="button" class="chip" value="allow">Allow <b></b></button><button type="button" class="chip" value="host">Host only <b></b></button><button type="button" class="chip" value="block">Block <b></b></button></div><input type="search" id="wabq" class="find" placeholder="Search domains" aria-label="Search domains" autocomplete="off"></div>
<p class="none" id="wabn" role="status" hidden>No domain matches your search.</p>
<form method="post" id="wabf"><div class="bulk" id="wabb" hidden><b role="status"></b><label>Set <select id="wabp"><option value="both">WHM and cPanel</option><option value="whm">WHM only</option><option value="cpanel">cPanel only</option></select> to</label><button type="button" data-mode="allow">Allow</button><button type="button" data-mode="host">Host only</button><button type="button" data-mode="block">Block</button><button type="button" class="plain" id="wabc">Clear selection</button></div><div class="list"><div class="row head"><label class="pickall"><input type="checkbox" id="waba" aria-label="Select all shown domains"><span>Main domain</span></label><div>$ports[0][1]</div><div>$ports[1][1]</div></div>};
    for my $d ( @{ $s->{'domains'} } ) {
        my $e = esc($d);
        print qq{<div class="row"><label class="name"><input type="checkbox" class="pick"><span>$e</span></label>};
        for my $p (@ports) {
            my $now = $s->{'rules'}{$d}{ $p->[0] } // 'allow';
            print qq{<fieldset><legend>$p->[1]</legend><div class="seg">};
            for my $m (@modes) {
                my $id = "$p->[0]-$m->[0]-$e"; my $on = $m->[0] eq $now ? ' checked' : '';
                print qq{<input type="radio" id="$id" name="$p->[0]:$e" value="$m->[0]"$on aria-label="$e, $p->[1]: $m->[1]"><label for="$id">$m->[1]</label>};
            }
            print '</div></fieldset>';
        }
        print '</div>';
    }
    print q{</div><div class="save" id="wabs"><span role="status">No unsaved changes</span><button type="button" id="wabu" hidden>Undo changes</button><button class="main" name="do" value="save">Save</button></div></form>
<script>} . slurp('app.js') . '</script>';
}
if ( $page eq 'about' ) {
    my $img = MIME::Base64::encode_base64( slurp('avatar.img'), '' ); my $type = $img =~ /^iVBOR/ ? 'png' : 'jpeg';
    my $now = esc( $u ? $u->{'installed'} : slurp('VERSION') =~ s/\s+//gr );
    my $state = $err || !$u ? '' : $u->{'available'} ? '<span class="pill new">Update ready</span>' : $u->{'same_number'} ? '' : '<span class="pill">Latest version</span>';
    print qq{<section class="card me"><img src="data:image/$type;base64,$img" alt="Photo of $me{name}"><div><p>Created by</p><h3>$me{name}</h3></div><a class="btn-link" href="$me{github}" target="_blank" rel="noopener noreferrer">github.com/$me{user}</a></section>
<div class="two"><section class="card"><h3>Version</h3><div class="num">$now $state</div>};
    if ( $u && $u->{'available'} ) {
        print '<div class="new-ver"><h4>What is new in ' . esc( $u->{'version'} ) . '</h4><ul>' . join( '', map { '<li><span>' . esc( $_->{date} ) . '</span>' . esc( $_->{text} ) . '</li>' } @{ $u->{'changes'} } ) . '</ul><details><summary>Files that change</summary><p>' . esc( join ', ', @{ $u->{'files'} } ) . '</p></details></div>';
    }
    elsif ( $u && $u->{'same_number'} ) { print '<p class="hint">GitHub has changed files, but the number in plugin/VERSION is still ' . $now . '. Raise it there to offer the update.</p>'; }
    print '<div class="acts">';
    if ( $u && $u->{'available'} ) { print '<form method="post"><input type="hidden" name="commit" value="' . esc( $u->{'commit'} ) . '"><button class="main" name="do" value="update">Update</button></form>'; }
    print '<form method="post"><button name="do" value="check">Check for updates</button></form>';
    if ( $u && $u->{'can_go_back'} ) { print '<form method="post"><button name="do" value="back">Go back to the earlier version</button></form>'; }
    print '</div><p class="hint">Your port rules stay as they are when you update.</p></section>
<section class="card"><h3>What WeAreBoss does</h3><ul class="does"><li><b>Controls sign-in pages</b>Choose which domains can open WHM and cPanel.</li><li><b>Keeps you in</b>The server address always stays open.</li><li><b>Leaves websites alone</b>Only ports 2087 and 2083 are affected.</li></ul></section></div>';
}
print '</div>';
Whostmgr::HTMLInterface::deffooter();
