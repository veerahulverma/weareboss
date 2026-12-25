#!/usr/local/cpanel/3rdparty/bin/perl
# WeAreBoss - WHM page. Each menu item is one page; add new ones to @menu.
use strict; use warnings;
use lib '/usr/local/cpanel';
use Whostmgr::ACLS (); use Whostmgr::HTMLInterface (); use Cpanel::Form (); use Cpanel::JSON (); use Cpanel::SafeRun::Object (); use MIME::Base64 ();
my $HOME = '/usr/local/cpanel/whostmgr/docroot/cgi/weareboss';
my %me = ( name => 'Rahul Verma', user => 'veerahulverma', github => 'https://github.com/veerahulverma' );
my @menu = ( [ ports => 'Allow Port' ], [ https => 'HTTPS Redirect' ], [ cloudflare => 'Cloudflare' ], [ about => 'About' ] );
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
sub tasks { my ( $d, $e ) = tool( 'tasks.py', [ @{ $_[0] } ], $_[1] ); return ( $d, $e || ( $d && $d->{'error'} ) ); }
sub updater { my ( $d, $e ) = tool( 'updater.py', [@_] ); return ( $d, $e || ( $d && $d->{'error'} ) ); }
my $f = Cpanel::Form::parseform(); my $post = ( $ENV{'REQUEST_METHOD'} // '' ) eq 'POST';
my $page = ( grep { $_->[0] eq ( $f->{'page'} // '' ) } @menu ) ? $f->{'page'} : $menu[0][0];
my ( $s, $err, $msg, $warn );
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
my $t;
if ( $page eq 'https' || $page eq 'cloudflare' ) {
    my $do = $post ? $f->{'do'} // '' : '';
    if ( $page eq 'https' && $do eq 'save' ) {
        ( $t, $err ) = tasks( ['status'] );
        if ($t) {
            my @off = grep { !$f->{"go:$_"} } @{ $t->{'domains'} };
            ( $t, $err ) = tasks( ['https'], Cpanel::JSON::Dump( { on => $f->{'on'} ? 1 : 0, off => \@off } ) );
        }
        if ( $t && !$err ) {
            $msg = !$t->{'https'}{'on'} ? 'Saved. Port 80 opens sites without a redirect.' : 'Saved. Port 80 now redirects to https.';
            $warn = 'Left off: ' . join( ', ', @{ $t->{'left'} } ) . '. Cloudflare sends its visitors to port 80, so a redirect would loop and close the site. Set its SSL mode to Full (strict) in Cloudflare, then turn it on here.' if @{ $t->{'left'} // [] };
            $warn .= ( $warn ? ' ' : '' ) . 'Turned on, but not tested: ' . join( ', ', @{ $t->{'unsure'} } ) . '. Open each one to make sure it works.' if @{ $t->{'unsure'} // [] };
        }
    }
    elsif ( $page eq 'cloudflare' && $do =~ /^(cfips|tunnel)-(on|off)$/ ) { ( $t, $err ) = tasks( [ 'switch', $1, $2 ] ); $msg = 'Saved.' if !$err; }
    elsif ( $page eq 'cloudflare' && $do eq 'cfips' ) { ( $t, $err ) = tasks( ['cfips'] ); $msg = 'The list was checked.' if !$err; }
    elsif ( $page eq 'cloudflare' && $do eq 'restart' ) { ( $t, $err ) = tasks( [ 'restart', $f->{'id'} // '' ] ); $msg = 'The tunnel is running again.' if !$err; }
    else { ( $t, $err ) = tasks( ['status'] ); }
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
note( 'warn', esc($warn) ) if $warn;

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
if ( $page eq 'https' && $t ) {
    my %off = map { $_ => 1 } @{ $t->{'https'}{'off'} };
    my $on = $t->{'https'}{'on'} ? ' checked' : '';
    print qq{<form method="post"><section class="card line"><div><h3>Redirect port 80 to https</h3><p class="hint">Port 80 stays open, but only sends visitors to the same address on https. Certificate checks still work.</p></div><label class="sw"><input type="checkbox" name="on" value="1"$on aria-label="Redirect port 80 to https"><i></i></label></section>
<p class="hint">Each choice also covers the subdomains. New domains are redirected too. A domain whose Cloudflare SSL mode is Flexible would loop, so it is tested when you save and left off if needed. If you change a domain back to Flexible later, turn it off here first.</p>
<div class="list">};
    for my $d ( @{ $t->{'domains'} } ) {
        my $e = esc($d); my $c = $off{$d} ? '' : ' checked';
        print qq{<div class="row two-col"><span class="name">$e</span><label class="sw"><input type="checkbox" name="go:$e" value="1"$c aria-label="Redirect $e to https"><i></i></label></div>};
    }
    print q{</div><div class="save"><span>Saving can take up to a minute</span><button class="main" name="do" value="save">Save</button></div></form>};
}
if ( $page eq 'cloudflare' && $t ) {
    my ( $c, $w ) = ( $t->{'cfips'}, $t->{'tunnel'} );
    my $pill = sub { return $_[0] ? '<span class="pill">' . $_[1] . '</span>' : '<span class="pill off">' . $_[2] . '</span>'; };
    my $form = sub { my ( $do, $text, $class ) = @_; return qq{<form method="post"><button class="$class" name="do" value="$do">$text</button></form>}; };
    print '<div class="two"><section class="card"><h3>Address list ' . $pill->( $c->{'on'}, 'Updates daily', 'Not updating' ) . '</h3>';
    if ( !$c->{'ready'} ) { print '<p class="hint">This server has no firewall sets named cloudflare4 and cloudflare6, so there is no list to update.</p>'; }
    else {
        print '<p class="hint">Once a day at 04:20 the official Cloudflare list is read and used for ports 80 and 443. A list that looks wrong is not used.</p><dl class="facts"><div><dt>Ports 80 and 443</dt><dd>' . ( $c->{'guarded'} ? 'Open to Cloudflare only' : 'Not limited to Cloudflare' ) . "</dd></div><div><dt>Ranges in use</dt><dd>$c->{'v4'} IPv4, $c->{'v6'} IPv6</dd></div><div><dt>Last check</dt><dd>";
        if ( my $l = $c->{'last'} ) { my @d = localtime $l->{'at'}; print sprintf( '%d %s %d, %02d:%02d. ', $d[3], (qw(Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec))[ $d[4] ], $d[5] + 1900, $d[2], $d[1] ) . esc( $l->{'text'} ); }
        else { print 'Not checked yet'; }
        print '</dd></div></dl><div class="acts">' . $form->( 'cfips', 'Check now', '' ) . ( $c->{'on'} ? $form->( 'cfips-off', 'Stop daily update', '' ) : $form->( 'cfips-on', 'Update daily', 'main' ) ) . '</div><p class="hint">Stopping the update does not open the ports.</p>';
    }
    print '</section><section class="card"><h3>Tunnels ' . $pill->( $w->{'on'}, 'Watched', 'Not watched' ) . '</h3><p class="hint">Every 10 minutes each tunnel is checked. One that is down is started. If it does not come back, an email goes to ' . esc( $t->{'contact'} || 'the WHM contact address, which is not set' ) . '.</p>';
    print '<p class="hint">No Cloudflare Tunnel was found on this server.</p>' if !@{ $w->{'items'} };
    print '<ul class="tun">';
    for my $i ( @{ $w->{'items'} } ) {
        my ( $id, $n ) = ( esc( $i->{'id'} ), esc( $i->{'name'} ) );
        print qq{<li><div><b>$n</b> } . $pill->( $i->{'up'}, 'Connected', 'Down' ) . '<p>' . esc( $i->{'where'} ) . '</p><p>' . esc( join( ', ', @{ $i->{'names'} } ) || 'No names added' ) . qq{</p></div><form method="post"><input type="hidden" name="id" value="$id"><button name="do" value="restart" aria-label="Restart $n" onclick="return confirm('Restart this tunnel? Everything opened through it stops for a few seconds, WHM too if you use it that way.')">Restart</button></form></li>};
    }
    print '</ul><div class="acts">' . ( $w->{'on'} ? $form->( 'tunnel-off', 'Stop watching', '' ) : $form->( 'tunnel-on', 'Watch tunnels', 'main' ) ) . '</div></section></div>';
    print '<section class="card events"><h3>Recent activity</h3>' . ( @{ $t->{'events'} } ? '<ul>' . join( '', map { my ( $d, $x ) = /^(\S+ \S+) (.*)$/; '<li><span>' . esc($d) . '</span>' . esc($x) . '</li>' } @{ $t->{'events'} } ) . '</ul>' : '<p class="hint">Nothing yet.</p>' ) . '</section>';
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
    print '</div><p class="hint">Your choices stay as they are when you update.</p></section>
<section class="card"><h3>What WeAreBoss does</h3><ul class="does"><li><b>Controls sign-in pages</b>Choose which domains can open WHM and cPanel.</li><li><b>Keeps you in</b>The server address stays open on ports 2087 and 2083.</li><li><b>Sends port 80 to https</b>Tests each domain first, so none ends in a loop.</li><li><b>Looks after Cloudflare</b>Keeps the address list current and restarts a tunnel that is down.</li></ul></section></div>';
}
print '</div>';
Whostmgr::HTMLInterface::deffooter();
